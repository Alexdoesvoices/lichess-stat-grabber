"""Shared value formatting helpers used by both the dashboard and overlays."""

from __future__ import annotations

from datetime import datetime, timezone


def human_date(value: str | int | float | None) -> str:
    """Format a Lichess timestamp for display.

    Lichess sends timestamps as milliseconds since the Unix epoch, but we also
    tolerate ISO-8601 strings just in case.
    """
    if value is None or value == "":
        return "-"
    if isinstance(value, (int, float)):
        try:
            parsed = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return str(value)
        return parsed.strftime("%b %d, %Y")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.strftime("%b %d, %Y")


def play_time(seconds: int | float | dict | None) -> str:
    """Render a Lichess play time as a compact human-readable string.

    Lichess returns ``playTime`` as ``{"total": <seconds>, "tv": <seconds>}``,
    but a plain number is accepted too.
    """
    if isinstance(seconds, dict):
        seconds = seconds.get("total")
    if not seconds:
        return "0m"
    days, remainder = divmod(int(seconds), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes and not days:
        parts.append(f"{minutes}m")
    return " ".join(parts) or "0m"
