"""Sliding-window in-memory rate limiter for API abuse protection."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._override_limits: dict[str, int] = {}

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._override_limits.clear()

    def set_limit_for_testing(self, scope: str, limit_per_minute: int) -> None:
        with self._lock:
            self._override_limits[scope] = limit_per_minute

    def check(self, key: str, scope: str, limit_per_minute: int) -> None:
        now = time.monotonic()
        window = 60.0
        effective_limit = self._override_limits.get(scope, limit_per_minute)
        bucket_key = f"{scope}:{key}"
        with self._lock:
            q = self._buckets[bucket_key]
            while q and (now - q[0]) > window:
                q.popleft()
            if len(q) >= effective_limit:
                retry_after = max(1, int(window - (now - q[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded. Please retry in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _auth_limit(request: Request, scope: str) -> None:
    settings = get_settings()
    limit = settings.AUTH_RATE_LIMIT_PER_MINUTE
    # Allow comfortable local dev verification/testing on loopback without weakening prod/test limits
    if settings.APP_ENV == "development" and get_client_ip(request) in {"127.0.0.1", "::1", "localhost"}:
        limit = max(limit, 60)
    rate_limiter.check(get_client_ip(request), scope, limit)


def limit_auth(request: Request) -> None:
    _auth_limit(request, "auth")


def limit_auth_register(request: Request) -> None:
    _auth_limit(request, "auth_register")


def limit_auth_verify(request: Request) -> None:
    _auth_limit(request, "auth_verify")


def limit_auth_resend(request: Request) -> None:
    _auth_limit(request, "auth_resend")


def limit_auth_reset(request: Request) -> None:
    _auth_limit(request, "auth_reset")


def limit_upload(request: Request) -> None:
    settings = get_settings()
    rate_limiter.check(get_client_ip(request), "upload", settings.UPLOAD_RATE_LIMIT_PER_MINUTE)


def limit_api(request: Request) -> None:
    settings = get_settings()
    rate_limiter.check(get_client_ip(request), "api", settings.RATE_LIMIT_REQUESTS_PER_MINUTE)
