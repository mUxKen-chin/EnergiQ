"""Small in-process sliding-window rate limiter.

EnergiQ runs as a single API process, so an in-memory limiter is sufficient and avoids adding
infrastructure. Limits are keyed by an action name plus a caller identifier (client IP and/or
email address) and are enforced before expensive or sensitive work (password hashing, SMTP,
Chromium) happens.
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    PRUNE_EVERY = 1000          # hits between sweeps of idle keys
    MAX_WINDOW_SECONDS = 3600    # longest window used by any limit

    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._since_prune = 0

    def _prune(self, now: float):
        """Drop keys with no recent hits so memory does not grow with every new IP or email."""
        stale = [k for k, b in self._hits.items() if not b or now - b[-1] >= self.MAX_WINDOW_SECONDS]
        for key in stale:
            del self._hits[key]

    def hit(self, key: str, limit: int, window_seconds: int) -> int | None:
        """Record a hit. Returns None when allowed, otherwise seconds until a retry is allowed."""
        now = time.monotonic()
        with self._lock:
            self._since_prune += 1
            if self._since_prune >= self.PRUNE_EVERY:
                self._since_prune = 0
                self._prune(now)
            bucket = self._hits[key]
            while bucket and now - bucket[0] >= window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                return max(1, int(window_seconds - (now - bucket[0])) + 1)
            bucket.append(now)
            return None

    def reset(self):
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else 'unknown'


def enforce(key: str, limit: int, window_seconds: int, message: str = 'Too many attempts. Please wait and try again.'):
    retry_after = limiter.hit(key, limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            429, detail={'code': 'RATE_LIMITED', 'message': message, 'retry_after': retry_after},
            headers={'Retry-After': str(retry_after)},
        )
