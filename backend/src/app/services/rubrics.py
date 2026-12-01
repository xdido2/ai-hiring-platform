"""Rubrics: versioned, frozen once active (FR-B-02..05, EC-R-03).

- A draft is edited in place.
- An active or archived rubric is never mutated: "editing" it creates
  version + 1 as a new draft, copying the criteria with the changes applied.
  A session pins the exact rubric id it ran against, so old scorecards keep
  their meaning.
- Activation checks the weight sum, archives the previous active version and
  activates this one in one transaction; the partial unique index makes two
  concurrent activations end as one success and one 409 (FR-B-04).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Job, Rubric, RubricCriterion
from app.deps import RequestMeta
from app.domain.enums import JobStatus, RubricStatus
from app.domain.rubric.scoring import weights_problem
from app.errors import Conflict, NotFound, Unprocessable
from app.security.rbac import StaffPrincipal
from app.services import audit
from app.services.jobs import get_visible_job, visible_jobs


async def get_rubric(db: AsyncSession, principal: StaffPrincipal, rubric_id: uuid.UUID) -> Rubric:
    query = (
        select(Rubric)
        .join(Job, Job.id == Rubric.job_id)
        .where(
            Rubric.id == rubric_id, Job.id.in_(visible_jobs(principal).with_only_columns(Job.id))
        )
        .options(selectinload(Rubric.criteria))
    )
    rubric = (await db.execute(query)).scalar_one_or_none()
    if rubric is None:
        raise NotFound("rubric not found")
    return rubric


async def list_rubrics(
    db: AsyncSession, principal: StaffPrincipal, job_id: uuid.UUID
) -> list[Rubric]:
    await get_visible_job(db, principal, job_id)
    result = await db.execute(
        select(Rubric)
        .where(Rubric.job_id == job_id)
        .order_by(Rubric.version.desc())
        .options(selectinload(Rubric.criteria))
    )
    return list(result.scalars())


def _criteria_rows(rubric_id: uuid.UUID, criteria: list[dict[str, Any]]) -> list[RubricCriterion]:
    codes = [c["code"] for c in criteria]
    if len(set(codes)) != len(codes):
        raise Unprocessable("criterion codes must be unique within a rubric")
    return [
        RubricCriterion(
            rubric_id=rubric_id,
            order_index=c["order_index"] if c.get("order_index") is not None else index,
            **{k: v for k, v in c.items() if k != "order_index"},
        )
        for index, c in enumerate(criteria)
    ]


async def _next_version(db: AsyncSession, job_id: uuid.UUID) -> int:
    current = (
        await db.execute(select(func.max(Rubric.version)).where(Rubric.job_id == job_id))
    ).scalar()
    return int(current or 0) + 1


async def create_rubric(
    db: AsyncSession,
    principal: StaffPrincipal,
    job_id: uuid.UUID,
    data: dict[str, Any],
    meta: RequestMeta,
) -> Rubric:
    job = await get_visible_job(db, principal, job_id)
    if job.status is JobStatus.closed:
        raise Conflict("a closed job cannot get a new rubric")
    # Lock the job row so two concurrent creates cannot pick the same version.
    await db.execute(select(Job.id).where(Job.id == job.id).with_for_update())
    rubric = Rubric(
        job_id=job.id,
        version=await _next_version(db, job.id),
        pass_threshold=data.get("pass_threshold"),
        scoring_notes=data.get("scoring_notes"),
        created_by=principal.user_id,
    )
    db.add(rubric)
    await db.flush()
    db.add_all(_criteria_rows(rubric.id, data["criteria"]))
    audit.record(
        db,
        actor=principal,
        action="rubric.created",
        entity_type="rubric",
        entity_id=rubric.id,
        payload={"job_id": str(job.id), "version": rubric.version},
        meta=meta,
    )
    await db.commit()
    return await get_rubric(db, principal, rubric.id)


async def update_rubric(
    db: AsyncSession,
    principal: StaffPrincipal,
    rubric_id: uuid.UUID,
    data: dict[str, Any],
    meta: RequestMeta,
) -> Rubric:
    rubric = await get_rubric(db, principal, rubric_id)
    if rubric.status is RubricStatus.draft:
        rubric.pass_threshold = data.get("pass_threshold", rubric.pass_threshold)
        rubric.scoring_notes = data.get("scoring_notes", rubric.scoring_notes)
        if "criteria" in data:
            await db.execute(delete(RubricCriterion).where(RubricCriterion.rubric_id == rubric.id))
            db.add_all(_criteria_rows(rubric.id, data["criteria"]))
        audit.record(
            db,
            actor=principal,
            action="rubric.updated",
            entity_type="rubric",
            entity_id=rubric.id,
            meta=meta,
        )
        await db.commit()
        db.expunge(rubric)
        return await get_rubric(db, principal, rubric.id)
    # Frozen: edit means a new version (EC-R-03).
    criteria = data.get("criteria") or [
        {
            "code": c.code,
            "title": c.title,
            "description": c.description,
            "kind": c.kind,
            "weight": c.weight,
            "max_score": c.max_score,
            "probe_hint": c.probe_hint,
            "order_index": c.order_index,
        }
        for c in rubric.criteria
    ]
    return await create_rubric(
        db,
        principal,
        rubric.job_id,
        {
            "pass_threshold": data.get("pass_threshold", rubric.pass_threshold),
            "scoring_notes": data.get("scoring_notes", rubric.scoring_notes),
            "criteria": criteria,
        },
        meta,
    )


async def activate_rubric(
    db: AsyncSession, principal: StaffPrincipal, rubric_id: uuid.UUID, meta: RequestMeta
) -> Rubric:
    rubric = await get_rubric(db, principal, rubric_id)
    if rubric.status is not RubricStatus.draft:
        raise Conflict(f"only a draft rubric can be activated (this one is {rubric.status.value})")
    problem = weights_problem([(c.kind, Decimal(c.weight)) for c in rubric.criteria])
    if problem:
        raise Conflict(problem)
    now = datetime.now(UTC)
    try:
        await db.execute(
            update(Rubric)
            .where(Rubric.job_id == rubric.job_id, Rubric.status == RubricStatus.active)
            .values(status=RubricStatus.archived)
        )
        await db.execute(
            update(Rubric)
            .where(Rubric.id == rubric.id)
            .values(status=RubricStatus.active, activated_at=now)
        )
        audit.record(
            db,
            actor=principal,
            action="rubric.activated",
            entity_type="rubric",
            entity_id=rubric.id,
            payload={"job_id": str(rubric.job_id), "version": rubric.version},
            meta=meta,
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        # ux_rubrics_one_active_per_job: someone else activated first.
        raise Conflict("another rubric was activated for this job at the same time") from None
    db.expunge_all()
    return await get_rubric(db, principal, rubric.id)
