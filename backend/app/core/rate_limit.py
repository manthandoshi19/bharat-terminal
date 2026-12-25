from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.core.config import settings


class SlidingWindowRateLimiter:
    """In-memory per-key sliding-window rate limiter.

    Prototype-only: state lives in this process and is neither persisted nor
    shared across multiple workers/instances. Use a shared store (e.g. Redis)
    behind a reverse proxy for production deployments.

    All state mutations are guarded by a lock so the limiter is thread-safe.
    """

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be greater than zero")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be greater than zero")
        self._max_requests = max_requests
        self._window_seconds = float(window_seconds)
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @property
    def max_requests(self) -> int:
        return self._max_requests

    @property
    def window_seconds(self) -> float:
        return self._window_seconds

    def check(self, key: str) -> tuple[bool, int]:
        """Attempt a request for ``key``.

        Returns ``(allowed, retry_after_seconds)``. When allowed, the attempt is
        recorded and ``retry_after_seconds`` is ``0``. When limited, no attempt
        is recorded and ``retry_after_seconds`` is at least ``1``.
        """
        bucket_key = key or "unknown"
        now = self._clock()
        cutoff = now - self._window_seconds

        with self._lock:
            hits = self._hits.get(bucket_key)
            if hits is None:
                hits = deque()
                self._hits[bucket_key] = hits

            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= self._max_requests:
                retry_after = max(1, math.ceil(hits[0] + self._window_seconds - now))
                return False, retry_after

            hits.append(now)
            return True, 0

    def enforce(self, key: str) -> None:
        """Raise HTTP 429 (with ``Retry-After``) when the limit is exceeded."""
        allowed, retry_after = self.check(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    def reset(self, key: str | None = None) -> None:
        """Clear the window for one key, or all keys when ``key`` is ``None``."""
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


def get_client_ip(request: Request) -> str:
    """Return the direct peer IP address for rate-limit bucketing.

    ``X-Forwarded-For`` is intentionally ignored here because it is client
    controlled unless a trusted reverse proxy overwrites it.
    """
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


auth_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.auth_rate_limit_max_requests,
    window_seconds=settings.auth_rate_limit_window_seconds,
)


def auth_rate_limit(request: Request) -> None:
    """FastAPI dependency that rate-limits authentication endpoints per client IP."""
    auth_rate_limiter.enforce(get_client_ip(request))


def reset_auth_rate_limit() -> None:
    """Clear all in-memory authentication rate-limit state (useful for tests)."""
    auth_rate_limiter.reset()


assistant_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.assistant_rate_limit_max_requests,
    window_seconds=settings.assistant_rate_limit_window_seconds,
)


def enforce_assistant_rate_limit(user_id: int, request: Request) -> None:
    """Rate-limit AI assistant chat per authenticated user ID (and peer IP)."""
    bucket = f"user:{user_id}:{get_client_ip(request)}"
    allowed, retry_after = assistant_rate_limiter.check(bucket)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many assistant requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def reset_assistant_rate_limit() -> None:
    """Clear all in-memory assistant rate-limit state (useful for tests)."""
    assistant_rate_limiter.reset()
