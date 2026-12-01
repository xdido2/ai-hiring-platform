"""Mounts the recruiter API under /api/v1.

Every router here except login sits behind `get_staff` at *router level*:
a candidate session credential is 403 on all of them (FR-A-01), and a new
endpoint added to any of these modules inherits the guard automatically.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import assistant, auth, jobs, pipeline
from app.deps import get_staff

router = APIRouter()
router.include_router(auth.public_router)

staff = APIRouter(dependencies=[Depends(get_staff)])
staff.include_router(auth.router)
staff.include_router(jobs.router)
staff.include_router(pipeline.router)
staff.include_router(assistant.router)
router.include_router(staff)
