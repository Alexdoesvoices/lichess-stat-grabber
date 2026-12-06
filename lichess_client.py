"""Lichess API access via the official ``berserk`` client.

Wraps the two public read-only endpoints we need and normalises errors into
:class:`LichessError`. A tiny time-based cache keeps us polite to Lichess when
overlays poll frequently.
"""

from __future__ import annotations

import time
from typing import Any

import berserk
from berserk.exceptions import ApiError

# Overlay/dashboard requests commonly poll every few seconds; cache briefly so
# many browser sources don't turn into many API calls.
CACHE_TTL_SECONDS = 20

_client: berserk.Client | None = None
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


class LichessError(Exception):
    """Raised for any failure while talking to the Lichess API."""


def _get_client() -> berserk.Client:
    """Return a lazily-created, shared berserk client (public data needs no token)."""
    global _client
    if _client is None:
        _client = berserk.Client()
    return _client


def _translate(exc: ApiError) -> LichessError:
    """Convert a berserk error into a friendly :class:`LichessError`."""
    status = getattr(exc, "status_code", None)
    if status == 404:
        return LichessError("No such Lichess user.")
    if status == 429:
        return LichessError("Rate limited by Lichess. Please wait a moment and retry.")
    return LichessError(f"Lichess API error: {exc}")


def get_user(username: str) -> dict[str, Any]:
    """Fetch a user's profile, perfs and game counts."""
    try:
        return _get_client().users.get_public_data(username)
    except ApiError as exc:
        raise _translate(exc) from exc


def get_rating_history(username: str) -> list[dict[str, Any]]:
    """Fetch a user's rating history grouped by game variant."""
    try:
        return _get_client().users.get_rating_history(username)
    except ApiError as exc:
        raise _translate(exc) from exc


def collect_stats(username: str, *, max_age: float = CACHE_TTL_SECONDS) -> dict[str, Any]:
    """Bundle the profile and rating history into a single payload (cached).

    Rating-history failures are tolerated so the dashboard still renders even if
    that secondary endpoint is unavailable.
    """
    key = username.lower()
    now = time.monotonic()
    cached = _cache.get(key)
    if cached is not None and now - cached[0] < max_age:
        return cached[1]

    user = get_user(username)
    try:
        history = get_rating_history(username)
    except LichessError:
        history = []

    data = {"user": user, "rating_history": history}
    _cache[key] = (now, data)
    return data
