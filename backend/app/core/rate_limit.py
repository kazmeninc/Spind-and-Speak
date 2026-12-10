"""In-process sliding-window rate limiter for sensitive endpoints.

Deliberately in-memory: the deployment unit is a single API process group and
adding Redis for this alone is not justified. Limits are therefore per worker
process; when scaling horizontally, enforce limits at the reverse proxy too or
swap the storage behind `RateLimiter` for a shared store.
"""
import time
from collections import deque

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import RateLimitedError

_MAX_TRACKED_KEYS = 50_000


class RateLimiter:
    def __init__(self, window_seconds: int = 60):
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        cutoff = now - self.window
        q = self._hits.get(key)
        if q is None:
            if len(self._hits) >= _MAX_TRACKED_KEYS:
                self._prune(cutoff)
            q = self._hits[key] = deque()
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= limit:
            retry_after = max(1, int(q[0] + self.window - now) + 1)
            raise RateLimitedError(
                "Too many requests. Please try again shortly.", retry_after=retry_after
            )
        q.append(now)

    def _prune(self, cutoff: float) -> None:
        stale = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
        for k in stale:
            del self._hits[k]
        if len(self._hits) >= _MAX_TRACKED_KEYS:  # under attack: fail safe, start over
            self._hits.clear()

    def reset(self) -> None:
        self._hits.clear()


auth_limiter = RateLimiter(window_seconds=60)


def client_ip(request: Request) -> str:
    """Peer address. Behind a reverse proxy run uvicorn with --proxy-headers and
    --forwarded-allow-ips so this is the real client; X-Forwarded-For is never
    parsed here because it is client-controlled when no trusted proxy exists."""
    return request.client.host if request.client else "unknown"


async def auth_rate_limit(request: Request) -> None:
    """Dependency: per-IP, per-endpoint limit on credential-handling routes."""
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    auth_limiter.check(
        f"{request.url.path}|{client_ip(request)}", settings.rate_limit_auth_per_minute
    )
