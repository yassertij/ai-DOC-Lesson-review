import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.core.config import settings

# shortcut: in-process memory, per worker; move to Redis/Postgres when running several workers (profile C)
_hits: dict[str, deque[float]] = defaultdict(deque)


def auth_rate_limit(request: Request) -> None:
    key = f"{request.url.path}:{request.client.host if request.client else '?'}"
    q, t = _hits[key], time.monotonic()
    while q and t - q[0] > 60:
        q.popleft()
    if len(q) >= settings.auth_rate_per_minute:
        raise HTTPException(429, "Too many requests")
    q.append(t)


def reset() -> None:
    _hits.clear()
