"""Background monitor that watches a user's stats and notifies subscribers.

Overlay pages (e.g. OBS browser sources) subscribe via Server-Sent Events so
they update the instant something changes, instead of polling on a timer.

The monitor runs a single background thread per process: it re-fetches the
configured user's stats every ``POLL_INTERVAL_SECONDS``, fingerprints the parts
that overlays can display, and publishes to subscriber queues only when that
fingerprint changes.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from typing import Any

import config
from lichess_client import LichessError, collect_stats

# How often the monitor asks Lichess for fresh data, in seconds. Lichess only
# reflects *completed* puzzles/games, so this just controls how quickly an
# overlay notices a change. Lower = snappier but more API calls.
POLL_INTERVAL_SECONDS = 5


def _fingerprint(stats: dict[str, Any]) -> str:
    """Return a stable string representing everything an overlay can show."""
    user = stats.get("user") or {}
    relevant = {
        "username": user.get("username"),
        "title": user.get("title"),
        "patron": user.get("patron"),
        "url": user.get("url"),
        "createdAt": user.get("createdAt"),
        "seenAt": user.get("seenAt"),
        "playTime": user.get("playTime"),
        "profile": user.get("profile"),
        "count": user.get("count"),
        "perfs": user.get("perfs"),
    }
    return json.dumps(relevant, sort_keys=True, default=str)


class StatsMonitor:
    """Watches one user's stats and fans changes out to subscribers."""

    def __init__(self, interval: float = POLL_INTERVAL_SECONDS) -> None:
        self.interval = interval
        self._subscribers: set[queue.Queue] = set()
        self._lock = threading.Lock()
        self._latest: dict[str, Any] | None = None
        self._error: str | None = None
        self._fingerprint: str | None = None
        self._started = False

    def start(self) -> None:
        """Start the background thread once (idempotent)."""
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._run, daemon=True, name="stats-monitor").start()

    def snapshot(self) -> tuple[dict[str, Any] | None, str | None]:
        """Return the most recent ``(stats, error)`` seen by the monitor."""
        return self._latest, self._error

    def subscribe(self) -> queue.Queue:
        """Register a subscriber queue that receives ``(stats, error)`` tuples.

        The queue is pre-seeded with the latest snapshot (if any) so a late
        subscriber immediately receives the current state, not just the next
        change.
        """
        channel: queue.Queue = queue.Queue(maxsize=16)
        with self._lock:
            self._subscribers.add(channel)
            latest, error = self._latest, self._error
        if latest is not None or error is not None:
            try:
                channel.put_nowait((latest, error))
            except queue.Full:
                pass
        return channel

    def unsubscribe(self, channel: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(channel)

    # -- internals ---------------------------------------------------------

    def _publish(self, stats: dict[str, Any] | None, error: str | None) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for channel in subscribers:
            try:
                channel.put_nowait((stats, error))
            except queue.Full:
                # A slow consumer will get the next change; skip this one.
                pass

    def _update(self, stats: dict[str, Any] | None, error: str | None) -> None:
        fingerprint = f"error:{error}" if error else _fingerprint(stats or {})
        if fingerprint == self._fingerprint:
            return
        self._fingerprint = fingerprint
        self._latest, self._error = stats, error
        self._publish(stats, error)

    def _run(self) -> None:
        while True:
            username = config.get_username()
            if not username:
                self._update(None, "No username configured.")
            else:
                try:
                    self._update(collect_stats(username, max_age=0), None)
                except LichessError as exc:
                    self._update(None, str(exc))
            time.sleep(self.interval)


_monitor = StatsMonitor()


def get_monitor() -> StatsMonitor:
    """Return the process-wide monitor instance."""
    return _monitor
