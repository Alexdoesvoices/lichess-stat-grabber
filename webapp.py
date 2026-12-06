"""Flask web application.

Serves:
  * ``/``                    - the stats dashboard
  * ``/settings``            - configure / change the Lichess username
  * ``/<spec>``              - OBS overlay for one or more stats (e.g. ``/blitz_rating``)
  * ``/api/stats``           - raw stats JSON for the configured user
  * ``/api/overlay/<spec>``  - resolved overlay values as JSON (used for polling)
"""

from __future__ import annotations

import json
import os
import queue
import sys

from flask import Flask, Response, jsonify, redirect, render_template, request, url_for

import config
import monitor
import overlay
from formatting import human_date, play_time
from lichess_client import LichessError, collect_stats

# Time controls we surface on the dashboard, in display order.
PERF_ORDER = [
    "ultraBullet",
    "bullet",
    "blitz",
    "rapid",
    "classical",
    "correspondence",
]

PERF_LABELS = overlay.PERF_LABELS


def _ordered_perfs(perfs: dict) -> list[dict]:
    """Return the user's perfs as a list ordered for display.

    Known time controls come first (in ``PERF_ORDER``); any remaining variants
    follow alphabetically.
    """
    remaining = [name for name in perfs if name not in PERF_ORDER]
    remaining.sort(key=lambda name: PERF_LABELS.get(name, name).lower())
    ordered = []
    for name in [*PERF_ORDER, *remaining]:
        perf = perfs.get(name)
        if not perf or perf.get("games", 0) == 0:
            continue
        ordered.append(
            {
                "name": name,
                "label": PERF_LABELS.get(name, name),
                "rating": perf.get("rating"),
                "provisional": perf.get("prov", False),
                "games": perf.get("games", 0),
                "progress": perf.get("prog", 0),
            }
        )
    return ordered


def _build_primary_chart(history: list[dict]) -> dict | None:
    """Build an SVG-friendly sparkline for the variant with the most data."""
    best = None
    for entry in history:
        points = entry.get("points") or []
        if len(points) >= 2 and (best is None or len(points) > len(best["points"])):
            best = entry
    if best is None:
        return None

    ratings = [point[3] for point in best["points"] if len(point) >= 4]
    if not ratings:
        return None

    width, height, pad = 800, 160, 12
    lo, hi = min(ratings), max(ratings)
    span = (hi - lo) or 1
    step = (width - 2 * pad) / (len(ratings) - 1)

    coords = []
    for index, rating in enumerate(ratings):
        x = pad + index * step
        y = height - pad - (rating - lo) / span * (height - 2 * pad)
        coords.append((round(x, 1), round(y, 1)))

    return {
        "name": PERF_LABELS.get(best.get("name"), best.get("name")),
        "path": " ".join(f"{'M' if i == 0 else 'L'}{x},{y}" for i, (x, y) in enumerate(coords)),
        "min": lo,
        "max": hi,
        "current": ratings[-1],
        "count": len(ratings),
    }


def _overlay_params(args) -> dict:
    """Parse overlay query-string options with safe defaults and clamps."""

    def _int(name: str, default: int, low: int, high: int) -> int:
        try:
            value = int(args.get(name, default))
        except (TypeError, ValueError):
            return default
        return max(low, min(high, value))

    layout = args.get("layout", "row").lower()
    if layout not in {"row", "column"}:
        layout = "row"

    return {
        "layout": layout,
        "show_label": args.get("label", "1") not in {"0", "false", "no"},
        "fit": args.get("fit", "1") not in {"0", "false", "no"},
        "size": _int("size", 36, 8, 200),
        "refresh": _int("refresh", 0, 0, 3600),
        "color": args.get("color", "#ffffff"),
        "bg": args.get("bg", "transparent"),
    }


def _resolve_payload(spec: str) -> dict:
    """Resolve a spec against the latest stats into a JSON-ready payload."""
    username = config.get_username()
    if not username:
        return {"items": [], "error": "No username configured."}
    try:
        stats = collect_stats(username)
    except LichessError as exc:
        return {"items": [], "error": str(exc)}
    return {"items": overlay.resolve_spec(spec, stats), "error": None}



def _resource_path(name: str) -> str:
    """Locate a bundled resource (``templates``/``static``) in dev or frozen mode.

    Under PyInstaller the files are unpacked next to the app at ``sys._MEIPASS``;
    otherwise they live beside this module.
    """
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def create_app() -> Flask:
    """Application factory."""
    app = Flask(
        __name__,
        template_folder=_resource_path("templates"),
        static_folder=_resource_path("static"),
    )
    app.jinja_env.filters["human_date"] = human_date
    app.jinja_env.filters["play_time"] = play_time

    @app.context_processor
    def inject_globals():
        return {"configured_username": config.get_username()}

    @app.route("/")
    def index():
        username = config.get_username()
        if not username:
            return redirect(url_for("settings"))

        error = None
        stats = None
        try:
            stats = collect_stats(username)
        except LichessError as exc:
            error = str(exc)

        context = {
            "error": error,
            "username": username,
            "example_tokens": overlay.example_tokens(),
        }
        if stats:
            user = stats["user"]
            context["user"] = user
            context["perfs"] = _ordered_perfs(user.get("perfs", {}))
            context["chart"] = _build_primary_chart(stats.get("rating_history", []))
        return render_template("index.html", **context)

    @app.route("/settings")
    def settings():
        return render_template(
            "settings.html",
            configured_username=config.get_username(),
            error=request.args.get("error"),
        )

    @app.route("/username", methods=["POST"])
    def set_username():
        username = (request.form.get("username") or "").strip()
        if not username:
            return redirect(url_for("settings", error="Please enter a username."))

        # Validate before saving so we never remember a bad name.
        try:
            user = collect_stats(username, max_age=0)["user"]
        except LichessError as exc:
            return redirect(url_for("settings", error=str(exc)))

        config.set_username(user.get("username", username))
        return redirect(url_for("index"))

    @app.route("/api/stats")
    def api_stats():
        username = config.get_username()
        if not username:
            return jsonify({"error": "No username configured."}), 400
        try:
            return jsonify(collect_stats(username))
        except LichessError as exc:
            return jsonify({"error": str(exc)}), 502

    @app.route("/api/overlay/<path:spec>")
    def api_overlay(spec: str):
        return jsonify(_resolve_payload(spec))

    @app.route("/events/<path:spec>")
    def events(spec: str):
        """Server-Sent Events stream: pushes ``spec`` values whenever they change.

        Puzzle values are *held* until a puzzle is completed (see
        :func:`overlay.resolve_spec_held`); pass ``?hold=0`` to disable that.
        """
        monitor.get_monitor().start()
        hold = request.args.get("hold", "1") not in {"0", "false", "no"}

        def stream():
            channel = monitor.get_monitor().subscribe()
            state: dict = {}
            last_sent: str | None = None

            def payload_for(stats: dict) -> dict:
                if hold:
                    items = overlay.resolve_spec_held(spec, stats, state)
                else:
                    items = overlay.resolve_spec(spec, stats)
                return {"items": items, "error": None}

            try:
                # Tell the browser how quickly to reconnect if the stream drops.
                yield "retry: 3000\n\n"

                username = config.get_username()
                if not username:
                    initial = {"items": [], "error": "No username configured."}
                else:
                    try:
                        initial = payload_for(collect_stats(username))
                    except LichessError as exc:
                        initial = {"items": [], "error": str(exc)}

                last_sent = json.dumps(initial, sort_keys=True)
                yield f"data: {last_sent}\n\n"

                while True:
                    try:
                        stats, error = channel.get(timeout=20)
                    except queue.Empty:
                        # Keep-alive comment so idle connections aren't dropped.
                        yield ": keep-alive\n\n"
                        continue

                    if error:
                        payload = {"items": [], "error": error}
                    else:
                        payload = payload_for(stats or {})
                    dumped = json.dumps(payload, sort_keys=True)
                    if dumped != last_sent:
                        last_sent = dumped
                        yield f"data: {dumped}\n\n"
            finally:
                monitor.get_monitor().unsubscribe(channel)

        return Response(
            stream(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    @app.route("/favicon.ico")
    def favicon():
        return "", 204

    @app.route("/<spec>")
    def overlay_view(spec: str):
        """Render an OBS-friendly overlay for the given stat spec."""
        params = _overlay_params(request.args)
        items: list[dict] = []
        error = None

        username = config.get_username()
        if not username:
            error = "No username configured."
        else:
            try:
                stats = collect_stats(username)
                items = overlay.resolve_spec(spec, stats)
            except LichessError as exc:
                error = str(exc)

        return render_template(
            "overlay.html",
            spec=spec,
            items=items,
            error=error,
            json_endpoint=url_for("api_overlay", spec=spec),
            events_endpoint=url_for("events", spec=spec),
            **params,
        )

    return app

