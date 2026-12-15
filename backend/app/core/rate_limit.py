"""Dependency-light in-process rate limiting.

This is an abuse brake for a single-process deployment (auth guessing,
LLM-cost and upload flooding). It is *not* distributed rate limiting: with
multiple workers/replicas each process keeps its own counters, so a gateway
or shared store (e.g. Redis) is still required for production scale-out.
Limits are read from Settings on every request so they can be tuned (and
tested) without code changes.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict

from fastapi import HTTPException, Request, status

from app.core.config import settings


class RateLimiter:
    """Fixed-window-ish sliding counter keyed by an arbitrary string."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> bool:
        """Record a hit; return False when the limit is exceeded."""
        if limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            cutoff = now - window_seconds
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = RateLimiter()


def rate_limit(bucket: str, setting_name: str) -> Callable:
    """FastAPI dependency enforcing a per-client, per-bucket limit.

    The client key is the remote address. Authenticated endpoints also pass
    through authentication first in practice because the endpoint itself
    depends on the current user; IP keying keeps this dependency usable on
    unauthenticated auth routes too.
    """

    async def _dependency(request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        limit = int(getattr(settings, setting_name))
        client = request.client.host if request.client else "unknown"
        if not rate_limiter.check(f"{bucket}:{client}", limit):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait a minute and try again.",
                headers={"Retry-After": "60"},
            )

    return _dependency
