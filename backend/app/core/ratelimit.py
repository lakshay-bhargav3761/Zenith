"""Sliding-window rate limiter. Uses Redis when configured (shared across workers), else in-process memory."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.core.config import settings

_lock = threading.Lock()
_hits: dict[str, deque] = defaultdict(deque)
_redis = None
if settings.redis_url:
    try:
        import redis

        _redis = redis.Redis.from_url(settings.redis_url)
    except Exception:  # pragma: no cover
        _redis = None


def client_ip(request: Request) -> str:
    # Never read X-Forwarded-For here: any client can set it to dodge rate limits. Behind the reverse proxy,
    # uvicorn runs with --proxy-headers and only the proxy can reach it, so request.client is already the real IP.
    return request.client.host if request.client else "unknown"


def hit(key: str, limit: int, window: int) -> bool:
    """Record a hit; return True if allowed."""
    now = time.time()
    if _redis is not None:
        try:
            k = f"rl:{key}"
            pipe = _redis.pipeline()
            pipe.zremrangebyscore(k, 0, now - window)
            pipe.zadd(k, {f"{now}": now})
            pipe.zcard(k)
            pipe.expire(k, window)
            _, _, count, _ = pipe.execute()
            return count <= limit
        except Exception:
            pass
    with _lock:
        q = _hits[key]
        while q and q[0] < now - window:
            q.popleft()
        q.append(now)
        return len(q) <= limit


def reset() -> None:
    with _lock:
        _hits.clear()


def auth_limiter(request: Request) -> None:
    if settings.environment == "test":
        return
    if not hit(f"auth:{client_ip(request)}", settings.auth_rate_limit, settings.auth_rate_window_seconds):
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
