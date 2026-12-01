"""Jobs and rubrics. Reads for any staff principal; writes need `recruiter`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.v1.schemas.jobs import (
    JobCreate,
    JobOut,
    JobTransition,
    JobUpdate,
    RubricCreate,
    RubricOut,
    RubricUpdate,
)
from app.deps import (
    RecruiterDep,
    RequestMetaDep,
    SessionDep,
    StaffDep,
)
from app.domain.enums import JobStatus
from app.services import jobs as job_service
from app.services import rubrics as rubric_service

router = APIRouter(tags=["jobs"])


@router.get("/jobs")
async def list_jobs(
    principal: StaffDep, db: SessionDep, status: JobStatus | None = None
) -> list[JobOut]:
    return [JobOut.model_validate(j) for j in await job_service.list_jobs(db, principal, status)]


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
async def create_job(
    body: JobCreate, principal: RecruiterDep, db: SessionDep, meta: RequestMetaDep
) -> JobOut:
    return JobOut.model_validate(
        await job_service.create_job(db, principal, body.model_dump(), meta)
    )


@router.get("/jobs/{job_id}")
async def get_job(job_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> JobOut:
    return JobOut.model_validate(await job_service.get_visible_job(db, principal, job_id))


@router.patch("/jobs/{job_id}")
async def update_job(
    job_id: uuid.UUID,
    body: JobUpdate,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> JobOut:
    patch = body.model_dump(exclude_unset=True)
    return JobOut.model_validate(await job_service.update_job(db, principal, job_id, patch, meta))


@router.post("/jobs/{job_id}/transitions")
async def transition_job(
    job_id: uuid.UUID,
    body: JobTransition,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> JobOut:
    return JobOut.model_validate(
        await job_service.transition_job(db, principal, job_id, body.status, meta)
    )


@router.get("/jobs/{job_id}/rubrics")
async def list_rubrics(job_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> list[RubricOut]:
    return [
        RubricOut.model_validate(r)
        for r in await rubric_service.list_rubrics(db, principal, job_id)
    ]


@router.post("/jobs/{job_id}/rubrics", status_code=status.HTTP_201_CREATED)
async def create_rubric(
    job_id: uuid.UUID,
    body: RubricCreate,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> RubricOut:
    rubric = await rubric_service.create_rubric(db, principal, job_id, body.model_dump(), meta)
    return RubricOut.model_validate(rubric)


@router.get("/rubrics/{rubric_id}")
async def get_rubric(rubric_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> RubricOut:
    return RubricOut.model_validate(await rubric_service.get_rubric(db, principal, rubric_id))


@router.put("/rubrics/{rubric_id}")
async def update_rubric(
    rubric_id: uuid.UUID,
    body: RubricUpdate,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> RubricOut:
    """Edits a draft in place; for an active or archived rubric, returns the new version."""
    data = body.model_dump(exclude_unset=True)
    return RubricOut.model_validate(
        await rubric_service.update_rubric(db, principal, rubric_id, data, meta)
    )


@router.post("/rubrics/{rubric_id}/activate")
async def activate_rubric(
    rubric_id: uuid.UUID, principal: RecruiterDep, db: SessionDep, meta: RequestMetaDep
) -> RubricOut:
    return RubricOut.model_validate(
        await rubric_service.activate_rubric(db, principal, rubric_id, meta)
    )
