"""In-memory sliding-window rate limiter (single Render instance, so memory is enough)."""

import threading
import time
from collections import deque
from collections.abc import Callable

MAX_TRACKED_KEYS = 10_000


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Record a hit for key and tell whether it is within the limit."""
        now = self._clock()
        with self._lock:
            if key not in self._hits and len(self._hits) >= MAX_TRACKED_KEYS:
                self._purge(now)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True

    def _purge(self, now: float) -> None:
        expired = [k for k, hits in self._hits.items() if not hits or hits[-1] <= now - self._window]
        for key in expired:
            del self._hits[key]
        if len(self._hits) >= MAX_TRACKED_KEYS:
            # Still full: forget everything rather than grow without bound.
            self._hits.clear()


class AskLimits:
    """Per-client limit plus a global cap: the global cap protects the quota even if the
    client address is spoofed."""

    def __init__(self, per_client: RateLimiter, global_: RateLimiter) -> None:
        self._per_client = per_client
        self._global = global_

    def allow(self, client_key: str) -> bool:
        return self._per_client.allow(client_key) and self._global.allow("*")
