"""Gateway slot limiter: one counter per pool, shared by the API and the worker.

Why Redis and not an in-process semaphore (code-layout.md "Two placements"):
the gateway allows 4 concurrent calls per service for the whole project, and
the API and the worker are separate processes. Two correct-looking local
semaphores would together overrun the quota and turn it into 429s in the
middle of a live turn.

Model:
- `gw:{pool}:leases`   ZSET lease_id -> expiry_ms. A crashed holder's lease
                       simply expires; nothing has to clean up after it.
- `gw:{pool}:worker`   ZSET of the leases held by worker jobs.
- `gw:{pool}:waiters`  ZSET waiter_id -> priority * 1e13 + enqueue_ms, so the
                       head is always the highest-priority, oldest waiter.
- `gw:{pool}:wexp`     ZSET waiter_id -> expiry_ms, so an abandoned waiter
                       (cancelled task, dead process) stops blocking the head.
- `live:sessions`      the live-interview lease set (services/interview_session.py).
                       While it is non-empty a worker may hold at most
                       `worker_llm_slots_while_live` slots (NFR-05).

Priority: live > assistant > worker (ADR-0012). Only this module knows the numbers.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from enum import IntEnum
from typing import Literal, Protocol

from redis.asyncio import Redis

Pool = Literal["stt", "tts", "llm"]

LIVE_SESSIONS_KEY = "live:sessions"


class Priority(IntEnum):
    # Lower sorts first in the waiters ZSET.
    LIVE = 0
    ASSISTANT = 1
    WORKER = 2


class SlotTimeout(Exception):
    """No slot within the wait budget. Callers treat it as the gateway being busy."""


class SlotLimiter(Protocol):
    def slot(self, pool: Pool, priority: Priority) -> AbstractAsyncContextManager[None]: ...


_ACQUIRE = """
local leases, waiters, worker, live, wexp = KEYS[1], KEYS[2], KEYS[3], KEYS[4], KEYS[5]
local now = tonumber(ARGV[1])
local lease_id, waiter = ARGV[2], ARGV[3]
local limit, lease_ttl = tonumber(ARGV[4]), tonumber(ARGV[5])
local is_worker, worker_cap = ARGV[6] == '1', tonumber(ARGV[7])
local waiter_ttl, queue_score = tonumber(ARGV[8]), tonumber(ARGV[9])

redis.call('ZREMRANGEBYSCORE', leases, '-inf', now)
redis.call('ZREMRANGEBYSCORE', worker, '-inf', now)
redis.call('ZREMRANGEBYSCORE', live, '-inf', now)
local stale = redis.call('ZRANGEBYSCORE', wexp, '-inf', now)
for _, member in ipairs(stale) do
  redis.call('ZREM', waiters, member)
  redis.call('ZREM', wexp, member)
end

if not redis.call('ZSCORE', waiters, waiter) then
  redis.call('ZADD', waiters, queue_score, waiter)
end
redis.call('ZADD', wexp, now + waiter_ttl, waiter)

local head = redis.call('ZRANGE', waiters, 0, 0)[1]
if head ~= waiter then return 0 end
if redis.call('ZCARD', leases) >= limit then return 0 end
if is_worker and redis.call('ZCARD', live) > 0 and redis.call('ZCARD', worker) >= worker_cap then
  return 0
end

redis.call('ZADD', leases, now + lease_ttl, lease_id)
if is_worker then redis.call('ZADD', worker, now + lease_ttl, lease_id) end
redis.call('ZREM', waiters, waiter)
redis.call('ZREM', wexp, waiter)
return 1
"""

_RELEASE = """
redis.call('ZREM', KEYS[1], ARGV[1])
redis.call('ZREM', KEYS[2], ARGV[1])
return 1
"""

_LEASE_TTL_MS: dict[str, int] = {"stt": 60_000, "tts": 60_000, "llm": 180_000}
_POLL_SEC: dict[Priority, float] = {
    Priority.LIVE: 0.015,
    Priority.ASSISTANT: 0.04,
    Priority.WORKER: 0.1,
}


class RedisSlotLimiter:
    def __init__(
        self,
        redis: Redis,
        *,
        limits: dict[str, int],
        worker_slots_while_live: int,
        wait_timeout_sec: float,
    ) -> None:
        self._redis = redis
        self._limits = limits
        self._worker_cap = worker_slots_while_live
        self._wait_timeout = wait_timeout_sec
        self._acquire = redis.register_script(_ACQUIRE)
        self._release = redis.register_script(_RELEASE)

    @asynccontextmanager
    async def slot(self, pool: Pool, priority: Priority) -> AsyncIterator[None]:
        lease_id = uuid.uuid4().hex
        waiter = f"{priority.value}:{lease_id}"
        keys = [
            f"gw:{pool}:leases",
            f"gw:{pool}:waiters",
            f"gw:{pool}:worker",
            LIVE_SESSIONS_KEY,
            f"gw:{pool}:wexp",
        ]
        enqueue_ms = int(time.time() * 1000)
        queue_score = priority.value * 10**13 + enqueue_ms
        deadline = time.monotonic() + self._wait_timeout
        try:
            while True:
                now_ms = int(time.time() * 1000)
                granted = await self._acquire(
                    keys=keys,
                    args=[
                        now_ms,
                        lease_id,
                        waiter,
                        self._limits[pool],
                        _LEASE_TTL_MS[pool],
                        "1" if priority is Priority.WORKER else "0",
                        self._worker_cap,
                        5_000,
                        queue_score,
                    ],
                )
                if granted == 1:
                    break
                if time.monotonic() > deadline:
                    raise SlotTimeout(f"no {pool} slot within {self._wait_timeout}s")
                await asyncio.sleep(_POLL_SEC[priority])
        except BaseException:
            # Cancelled or timed out while waiting: leave the queue now rather
            # than block the head until the waiter entry expires.
            await self._redis.zrem(f"gw:{pool}:waiters", waiter)
            await self._redis.zrem(f"gw:{pool}:wexp", waiter)
            raise
        try:
            yield
        finally:
            await self._release(keys=[f"gw:{pool}:leases", f"gw:{pool}:worker"], args=[lease_id])


class NullLimiter:
    """For unit tests and fakes: no Redis, no rationing."""

    @asynccontextmanager
    async def slot(self, pool: Pool, priority: Priority) -> AsyncIterator[None]:
        yield
