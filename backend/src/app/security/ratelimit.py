"""Fixed-window counters in Redis (SEC-23 login, SEC-24 public apply).

The public apply endpoint must not be a way to spend AI budget or fill the
database, so it is limited per IP before anything is parsed.
"""

from __future__ import annotations

import hashlib

from redis.asyncio import Redis

from app.errors import TooManyRequests


async def hit(redis: Redis, *, bucket: str, key: str, limit: int, window_sec: int) -> None:
    digest = hashlib.sha256(key.encode()).hexdigest()[:24]  # no raw IPs in Redis keys
    name = f"rl:{bucket}:{digest}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(name)
        pipe.expire(name, window_sec, nx=True)
        count, _ = await pipe.execute()
    if int(count) > limit:
        ttl = await redis.ttl(name)
        raise TooManyRequests("too many requests, try again later", retry_after=max(1, int(ttl)))
