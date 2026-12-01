"""Jobs: create, edit, lifecycle (FR-B-01, FR-B-06, FR-B-07)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, Rubric, RubricCriterion
from app.deps import RequestMeta
from app.domain.enums import JobStatus, RubricStatus
from app.domain.lifecycle import can_transition_job
from app.domain.rubric.scoring import budget_problem, weights_problem
from app.errors import Conflict, NotFound
from app.security.rbac import StaffPrincipal
from app.services import audit

EDITABLE_FIELDS = {
    "title",
    "description",
    "interview_language",
    "interview_mode",
    "interviewer_voice_id",
    "interviewer_persona",
    "max_turns",
    "max_duration_sec",
}


def visible_jobs(principal: StaffPrincipal) -> Select[Job]:
    """The visibility rule in one place: recruiters see their own jobs, hiring
    managers see all. Every list, pipeline and assistant query starts here."""
    query = select(Job)
    if not principal.sees_all_jobs:
        query = query.where(Job.created_by == principal.user_id)
    return query


async def get_visible_job(db: AsyncSession, principal: StaffPrincipal, job_id: uuid.UUID) -> Job:
    job = (await db.execute(visible_jobs(principal).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise NotFound("job not found")
    return job


async def list_jobs(
    db: AsyncSession, principal: StaffPrincipal, status: JobStatus | None
) -> list[Job]:
    query = visible_jobs(principal).order_by(Job.created_at.desc())
    if status is not None:
        query = query.where(Job.status == status)
    return list((await db.execute(query)).scalars())


async def create_job(
    db: AsyncSession, principal: StaffPrincipal, fields: dict[str, Any], meta: RequestMeta
) -> Job:
    job = Job(created_by=principal.user_id, **fields)
    db.add(job)
    await db.flush()
    audit.record(
        db, actor=principal, action="job.created", entity_type="job", entity_id=job.id, meta=meta
    )
    await db.commit()
    return job


async def update_job(
    db: AsyncSession,
    principal: StaffPrincipal,
    job_id: uuid.UUID,
    patch: dict[str, Any],
    meta: RequestMeta,
) -> Job:
    job = await get_visible_job(db, principal, job_id)
    if job.status is JobStatus.closed:
        raise Conflict("a closed job cannot be edited")
    # Live sessions snapshot language, mode and budget at start (schema.dbml),
    # so editing them here never changes an interview already running.
    for key, value in patch.items():
        if key in EDITABLE_FIELDS:
            setattr(job, key, value)
    audit.record(
        db,
        actor=principal,
        action="job.updated",
        entity_type="job",
        entity_id=job.id,
        payload={"fields": sorted(patch)},
        meta=meta,
    )
    await db.commit()
    return job


async def active_rubric(db: AsyncSession, job_id: uuid.UUID) -> Rubric | None:
    result = await db.execute(
        select(Rubric).where(Rubric.job_id == job_id, Rubric.status == RubricStatus.active)
    )
    return result.scalar_one_or_none()


async def transition_job(
    db: AsyncSession,
    principal: StaffPrincipal,
    job_id: uuid.UUID,
    target: JobStatus,
    meta: RequestMeta,
) -> Job:
    job = await get_visible_job(db, principal, job_id)
    # Row lock: two concurrent transitions serialize instead of both reading "draft".
    await db.execute(select(Job.id).where(Job.id == job.id).with_for_update())
    await db.refresh(job)
    if not can_transition_job(job.status, target):
        raise Conflict(f"cannot move a job from {job.status.value} to {target.value}")
    if target is JobStatus.open:
        rubric = await active_rubric(db, job.id)
        if rubric is None:
            raise Conflict("a job can only be published with an active rubric")  # FR-B-02
        rows = (
            await db.execute(
                select(RubricCriterion.kind, RubricCriterion.weight).where(
                    RubricCriterion.rubric_id == rubric.id
                )
            )
        ).all()
        problem = weights_problem([(kind, weight) for kind, weight in rows]) or budget_problem(
            job.max_turns, [kind for kind, _ in rows]
        )
        if problem:
            raise Conflict(problem)
        if job.published_at is None:
            job.published_at = datetime.now(UTC)
    if target is JobStatus.closed:
        job.closed_at = datetime.now(UTC)
    previous = job.status
    job.status = target
    audit.record(
        db,
        actor=principal,
        action="job.status_changed",
        entity_type="job",
        entity_id=job.id,
        payload={"from": previous.value, "to": target.value},
        meta=meta,
    )
    await db.commit()
    return job


async def count_open_jobs(db: AsyncSession) -> int:
    return int(
        (await db.execute(select(func.count()).where(Job.status == JobStatus.open))).scalar_one()
    )
