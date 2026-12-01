"""Live-session cap and per-session lock, both in Redis (NFR-05, EC-N-03).

Cap: a ZSET of leases (member = session id, score = expiry in ms), not an
INCR/DECR counter (deviation #13). A counter leaks a slot forever when a
process dies between INCR and DECR; a lease simply expires. Connected
sessions renew their lease with every heartbeat; a disconnected one keeps it
for the grace window, so a candidate who refreshes the page cannot lose
their seat to someone else (EC-C-02: the cap applies to admission only).

Lock: `session:{id}:lock` = connection id, SET NX EX. One socket per
session at a time; renewal and release are compare-and-set, so a stale
connection can never release a lock it no longer owns.
"""

from __future__ import annotations

import time
import uuid

from redis.asyncio import Redis

from app.adapters.gateway.limiter import LIVE_SESSIONS_KEY

_ACQUIRE = """
local now, member, cap, expiry = tonumber(ARGV[1]), ARGV[2], tonumber(ARGV[3]), tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZSCORE', KEYS[1], member) then
  redis.call('ZADD', KEYS[1], expiry, member)
  return 1
end
if redis.call('ZCARD', KEYS[1]) >= cap then return 0 end
redis.call('ZADD', KEYS[1], expiry, member)
return 1
"""

_RENEW_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('EXPIRE', KEYS[1], ARGV[2])
end
return 0
"""

_RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


async def acquire_slot(redis: Redis, session_id: uuid.UUID, *, cap: int, ttl_sec: int) -> bool:
    granted = await redis.eval(  # type: ignore[misc]
        _ACQUIRE,
        1,
        LIVE_SESSIONS_KEY,
        str(_now_ms()),
        str(session_id),
        str(cap),
        str(_now_ms() + ttl_sec * 1000),
    )
    return bool(granted)


async def renew_slot(redis: Redis, session_id: uuid.UUID, *, ttl_sec: int) -> None:
    await redis.zadd(LIVE_SESSIONS_KEY, {str(session_id): _now_ms() + ttl_sec * 1000}, xx=True)


async def release_slot(redis: Redis, session_id: uuid.UUID) -> None:
    await redis.zrem(LIVE_SESSIONS_KEY, str(session_id))


async def live_count(redis: Redis) -> int:
    await redis.zremrangebyscore(LIVE_SESSIONS_KEY, "-inf", _now_ms())
    return int(await redis.zcard(LIVE_SESSIONS_KEY))


def lock_key(session_id: uuid.UUID) -> str:
    return f"session:{session_id}:lock"


async def take_lock(redis: Redis, session_id: uuid.UUID, owner: str, *, ttl_sec: int) -> bool:
    return bool(await redis.set(lock_key(session_id), owner, nx=True, ex=ttl_sec))


async def renew_lock(redis: Redis, session_id: uuid.UUID, owner: str, *, ttl_sec: int) -> bool:
    return bool(await redis.eval(_RENEW_LOCK, 1, lock_key(session_id), owner, str(ttl_sec)))  # type: ignore[misc]


async def release_lock(redis: Redis, session_id: uuid.UUID, owner: str) -> None:
    await redis.eval(_RELEASE_LOCK, 1, lock_key(session_id), owner)  # type: ignore[misc]


async def is_locked(redis: Redis, session_id: uuid.UUID) -> bool:
    return bool(await redis.exists(lock_key(session_id)))


def control_channel(session_id: uuid.UUID) -> str:
    """Pub/sub channel a recruiter abort is published on (EC-R-01)."""
    return f"session:{session_id}:control"
