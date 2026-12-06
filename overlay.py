"""Resolve overlay stat specs such as ``puzzle_rating+blitz_rating``.

A *spec* is one or more *tokens* joined by ``+``. A token is either a
profile-level field (``username``, ``wins``, ``win_rate`` ...) or a
``<perf>_<field>`` combination (``puzzle_rating``, ``blitz_games`` ...).

The ``+`` separator is used (rather than ``,``) so specs read cleanly in URLs.
"""

from __future__ import annotations

from typing import Any, Callable

from formatting import human_date, play_time

# Canonical perf keys on the Lichess user object. Matching is case-insensitive
# and ignores underscores, so ``ultra_bullet_rating`` and ``ultraBullet_rating``
# both resolve.
PERF_KEYS = [
    "ultraBullet",
    "bullet",
    "blitz",
    "rapid",
    "classical",
    "correspondence",
    "chess960",
    "crazyhouse",
    "antichess",
    "atomic",
    "horde",
    "kingOfTheHill",
    "racingKings",
    "threeCheck",
    "puzzle",
    "storm",
    "racer",
    "streak",
]
PERF_LOOKUP = {key.replace("_", "").lower(): key for key in PERF_KEYS}

PERF_LABELS = {
    "ultraBullet": "UltraBullet",
    "bullet": "Bullet",
    "blitz": "Blitz",
    "rapid": "Rapid",
    "classical": "Classical",
    "correspondence": "Correspondence",
    "chess960": "Chess960",
    "crazyhouse": "Crazyhouse",
    "antichess": "Antichess",
    "atomic": "Atomic",
    "horde": "Horde",
    "kingOfTheHill": "King of the Hill",
    "racingKings": "Racing Kings",
    "threeCheck": "Three-Check",
    "puzzle": "Puzzle",
    "storm": "Puzzle Storm",
    "racer": "Puzzle Racer",
    "streak": "Puzzle Streak",
}

# Supported fields for perf tokens.
PERF_FIELDS = {"rating", "games", "prog", "rd", "prov"}
FIELD_LABELS = {"rating": "", "games": "games", "prog": "progress", "rd": "RD", "prov": "prov"}


def _perf_label(perf: str, field: str) -> str:
    base = PERF_LABELS.get(perf, perf)
    suffix = FIELD_LABELS.get(field, field)
    return f"{base} {suffix}".strip()


def _count(user: dict, key: str, default: int = 0) -> int:
    return (user.get("count") or {}).get(key, default)


def _win_rate(user: dict) -> str:
    wins, losses, draws = _count(user, "win"), _count(user, "loss"), _count(user, "draw")
    total = wins + losses + draws
    if not total:
        return "-"
    return f"{wins / total * 100:.1f}%"


# Profile-level tokens: token -> (label, resolver(user) -> value)
PROFILE_TOKENS: dict[str, tuple[str, Callable[[dict], Any]]] = {
    "username": ("Username", lambda u: u.get("username") or "-"),
    "title": ("Title", lambda u: u.get("title") or "-"),
    "patron": ("Patron", lambda u: "yes" if u.get("patron") else "no"),
    "country": ("Country", lambda u: (u.get("profile") or {}).get("country") or "-"),
    "joined": ("Joined", lambda u: human_date(u.get("createdAt"))),
    "seen": ("Last seen", lambda u: human_date(u.get("seenAt"))),
    "play_time": ("Time played", lambda u: play_time(u.get("playTime"))),
    "total_games": ("Games", lambda u: _count(u, "all")),
    "rated_games": ("Rated games", lambda u: _count(u, "rated")),
    "wins": ("Wins", lambda u: _count(u, "win")),
    "losses": ("Losses", lambda u: _count(u, "loss")),
    "draws": ("Draws", lambda u: _count(u, "draw")),
    "win_rate": ("Win rate", _win_rate),
    "url": ("Profile URL", lambda u: u.get("url") or "-"),
}


def _format_value(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _resolve_token(token: str, user: dict, perfs: dict) -> dict[str, Any] | None:
    """Resolve a single token into ``{token, label, value, error}`` or None."""
    key = token.lower()

    profile = PROFILE_TOKENS.get(key)
    if profile is not None:
        label, resolver = profile
        return {
            "token": token,
            "label": label,
            "value": _format_value(resolver(user)),
            "error": False,
        }

    if "_" in token:
        perf_raw, _, field = token.rpartition("_")
        perf = PERF_LOOKUP.get(perf_raw.replace("_", "").lower())
        if perf is not None and field.lower() in PERF_FIELDS:
            field = field.lower()
            perf_data = perfs.get(perf) or {}
            return {
                "token": token,
                "label": _perf_label(perf, field),
                "value": _format_value(perf_data.get(field)),
                "error": False,
            }

    return None


def resolve_spec(spec: str, stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve an overlay spec (``a+b+c``) into a list of display items."""
    user = stats.get("user") or {}
    perfs = user.get("perfs") or {}
    items: list[dict[str, Any]] = []
    for raw in spec.split("+"):
        token = raw.strip()
        if not token:
            continue
        item = _resolve_token(token, user, perfs)
        if item is None:
            item = {"token": token, "label": token, "value": "?", "error": True}
        items.append(item)
    return items


# Perfs that represent puzzle solving. Only ``puzzle`` carries a rating; storm /
# racer / streak carry scores, so completion-gating is scoped to ``puzzle``.
PUZZLE_PERFS = {"puzzle"}


def puzzle_perf_of(token: str) -> str | None:
    """Return the perf name if ``token`` targets a puzzle-family perf, else None."""
    if "_" not in token:
        return None
    perf_raw, _, _field = token.rpartition("_")
    perf = PERF_LOOKUP.get(perf_raw.replace("_", "").lower())
    return perf if perf in PUZZLE_PERFS else None


def resolve_spec_held(spec: str, stats: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """Like :func:`resolve_spec`, but hold puzzle ratings until a puzzle is finished.

    The displayed puzzle value only changes when the number of rated puzzles
    played (``perfs.puzzle.games``) increases — i.e. when you complete a puzzle.
    Any other movement (a provisional/rating recalculation, or the same value
    being re-fetched mid-solve) is ignored, so the overlay holds steady while you
    are solving and only ticks over once the puzzle is done.

    ``state`` is a mutable dict the caller keeps across calls, holding::

        {"user": str, "games": {perf: int}, "values": {token: str}}

    Held values are dropped whenever the tracked user changes, so switching
    username shows the new user's numbers immediately instead of holding the
    previous user's puzzle rating.
    """
    user = stats.get("user") or {}
    perfs = user.get("perfs") or {}

    current_user = user.get("username") or user.get("id")
    if state.get("user") != current_user:
        # First call, or the tracked user changed -> forget anything we held.
        state.clear()
        state["user"] = current_user

    games_seen: dict[str, int] = state.setdefault("games", {})
    held_values: dict[str, str] = state.setdefault("values", {})

    items = resolve_spec(spec, stats)
    for item in items:
        perf = puzzle_perf_of(item["token"])
        if perf is None:
            continue
        games = (perfs.get(perf) or {}).get("games", 0)
        finished_before = games_seen.get(perf)
        if finished_before is not None and games <= finished_before:
            # No new completed puzzle since the last update -> keep showing the
            # value we already had.
            if item["token"] in held_values:
                item["value"] = held_values[item["token"]]
        else:
            held_values[item["token"]] = item["value"]
        games_seen[perf] = games

    return items


def example_tokens() -> list[str]:
    """Return a handful of example tokens for the dashboard help section."""
    return [
        "puzzle_rating",
        "blitz_rating",
        "bullet_rating",
        "rapid_rating",
        "wins",
        "losses",
        "win_rate",
        "total_games",
        "username",
        "joined",
    ]
