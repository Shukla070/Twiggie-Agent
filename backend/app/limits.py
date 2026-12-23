"""Limits how often one visitor can use the expensive or sensitive endpoints.

The counters live in memory, which is enough because we run a single server process.
"""

import time
from collections import defaultdict, deque

from fastapi import Request

from app.errors import TooManyRequests

WINDOW = 600  # seconds

_times: defaultdict[tuple[str, str], deque[float]] = defaultdict(deque)


class Limit:
    """Use as a dependency: `Depends(Limit("login", 20))` allows 20 per visitor in 10 minutes."""

    def __init__(self, name: str, allowed: int):
        self.name = name
        self.allowed = allowed

    async def __call__(self, request: Request) -> None:
        # Behind Caddy this is the address of the visitor, because uvicorn reads X-Forwarded-For.
        visitor = request.client.host if request.client else "unknown"
        now = time.monotonic()
        _forget_old(now)
        times = _times[self.name, visitor]
        if len(times) >= self.allowed:
            raise TooManyRequests(
                "too_many_requests", "Too many requests. Please wait a few minutes and try again."
            )
        times.append(now)


def _forget_old(now: float) -> None:
    for key, times in list(_times.items()):
        while times and times[0] <= now - WINDOW:
            times.popleft()
        if not times:
            del _times[key]
