"""Simple in-process rate limiter for sensitive endpoints."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request, status


class RateLimiter:
    def __init__(self, max_calls: int, window_seconds: float):
        self.max_calls = max_calls
        self.window = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max_calls:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait and try again.",
            )
        q.append(now)


# Conservative defaults for AI / upload endpoints
ai_limiter = RateLimiter(max_calls=30, window_seconds=60.0)
upload_limiter = RateLimiter(max_calls=40, window_seconds=60.0)
export_limiter = RateLimiter(max_calls=20, window_seconds=60.0)


def client_key(request: Request, suffix: str = "") -> str:
    host = request.client.host if request.client else "unknown"
    # Prefer session cookie segment if present
    sid = request.cookies.get("dizena_session", "")[:24]
    return f"{host}:{sid}:{suffix}"
