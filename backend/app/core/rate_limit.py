import asyncio
import time
from collections import OrderedDict, deque

from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings


class SlidingWindowRateLimiter:
    def __init__(self, max_keys: int = 1000) -> None:
        self._max_keys = max_keys
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def allow(
        self, key: str, limit: int, window_seconds: int = 60
    ) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds

        async with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                if len(self._buckets) >= self._max_keys:
                    self._prune_expired(cutoff)
                if len(self._buckets) >= self._max_keys:
                    self._buckets.popitem(last=False)
                bucket = deque()
                self._buckets[key] = bucket
            else:
                self._buckets.move_to_end(key)

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def _prune_expired(self, cutoff: float) -> None:
        expired_keys = [
            key
            for key, bucket in self._buckets.items()
            if not bucket or bucket[-1] <= cutoff
        ]
        for key in expired_keys:
            del self._buckets[key]


def get_request_settings(request: Request) -> Settings:
    return request.app.state.settings


async def enforce_rate_limit(
    request: Request,
    settings: Settings = Depends(get_request_settings),
) -> None:
    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    client_host = request.client.host if request.client else "unknown"
    allowed, retry_after = await limiter.allow(
        key=f"{client_host}:{request.url.path}",
        limit=settings.rate_limit_per_minute,
        window_seconds=60,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )
