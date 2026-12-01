"""Liveness probe (FR-H-02). Readiness, which checks every dependency, comes
with the provider adapters."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}
