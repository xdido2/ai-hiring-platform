"""Liveness and readiness, kept apart on purpose (FR-H-02).

Collapsing them means a slow database makes the container look dead, it gets
restarted, and the restart makes the database slower. Liveness touches
nothing; readiness reports every dependency separately.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

router = APIRouter(tags=["health"])

# The gateway check is a real call (the model card's `available` flag lies,
# ADR-0012), so it is cached rather than made on every probe.
_GATEWAY_CACHE_SEC = 60.0


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(request: Request, response: Response) -> dict[str, Any]:
    state = request.app.state
    checks: dict[str, dict[str, Any]] = {}

    async def check(name: str, probe: Any) -> None:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(probe(), timeout=3.0)
            checks[name] = {"ok": True, "ms": round((time.perf_counter() - started) * 1000, 1)}
        except Exception as error:  # readiness reports, it never raises
            checks[name] = {"ok": False, "error": type(error).__name__}

    async def postgres() -> None:
        async with state.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def redis() -> None:
        await state.redis.ping()

    async def storage() -> None:
        await state.providers.storage.ping()

    async def gateway() -> None:
        cached = getattr(state, "gateway_ready", None)
        now = time.monotonic()
        if cached is not None and now - cached[0] < _GATEWAY_CACHE_SEC:
            if not cached[1]:
                raise RuntimeError("gateway unavailable (cached)")
            return
        healthy = await state.providers.gateway_healthy()
        state.gateway_ready = (now, healthy)
        if not healthy:
            raise RuntimeError("gateway unavailable")

    await asyncio.gather(
        check("postgres", postgres),
        check("redis", redis),
        check("storage", storage),
        check("gateway", gateway),
    )
    healthy = all(item["ok"] for item in checks.values())
    if not healthy:
        response.status_code = 503
    return {"status": "ok" if healthy else "degraded", "checks": checks}
