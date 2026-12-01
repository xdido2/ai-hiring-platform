"""S3: job lifecycle, rubric versioning and the one-active-rubric rule."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.enums import CriterionKind, JobStatus, RubricStatus
from app.errors import Conflict, NotFound
from app.services import jobs as job_service
from app.services import rubrics as rubric_service
from tests.factories import DEFAULT_CRITERIA, META, make_job, make_rubric, make_user, principal


async def test_publish_requires_an_active_rubric(db: AsyncSession) -> None:
    owner = await make_user(db)
    job = await make_job(db, owner)
    with pytest.raises(Conflict, match="active rubric"):
        await job_service.transition_job(db, principal(owner), job.id, JobStatus.open, META)


async def test_publish_checks_budget_against_criteria(db: AsyncSession) -> None:
    # FR-B-07: two questionable criteria need at least two turns.
    owner = await make_user(db)
    job = await make_job(db, owner, max_turns=1)
    await make_rubric(db, job, owner)
    with pytest.raises(Conflict, match="needs at least 2"):
        await job_service.transition_job(db, principal(owner), job.id, JobStatus.open, META)


async def test_lifecycle_and_illegal_transition(db: AsyncSession) -> None:
    owner = await make_user(db)
    job = await make_job(db, owner)
    await make_rubric(db, job, owner)
    p = principal(owner)
    opened = await job_service.transition_job(db, p, job.id, JobStatus.open, META)
    assert opened.published_at is not None
    await job_service.transition_job(db, p, job.id, JobStatus.paused, META)
    await job_service.transition_job(db, p, job.id, JobStatus.closed, META)
    with pytest.raises(Conflict):
        await job_service.transition_job(db, p, job.id, JobStatus.open, META)  # closed is terminal


async def test_other_recruiters_job_is_404(db: AsyncSession) -> None:
    owner = await make_user(db)
    stranger = await make_user(db)
    job = await make_job(db, owner)
    with pytest.raises(NotFound):
        await job_service.get_visible_job(db, principal(stranger), job.id)


async def test_weights_validated_on_activation(db: AsyncSession) -> None:
    owner = await make_user(db)
    job = await make_job(db, owner)
    bad = [
        {**c, "code": f"c{i}", "weight": Decimal("0.3"), "kind": CriterionKind.required_skill}
        for i, c in enumerate(DEFAULT_CRITERIA)
    ]
    rubric = await rubric_service.create_rubric(
        db, principal(owner), job.id, {"criteria": bad}, META
    )
    with pytest.raises(Conflict, match=r"sum to 0\.9"):
        await rubric_service.activate_rubric(db, principal(owner), rubric.id, META)


async def test_editing_an_active_rubric_creates_a_new_version(db: AsyncSession) -> None:
    # FR-B-03 / EC-R-03: the version an interview used is immutable.
    owner = await make_user(db)
    job = await make_job(db, owner)
    p = principal(owner)
    first = await rubric_service.create_rubric(db, p, job.id, {"criteria": DEFAULT_CRITERIA}, META)
    first = await rubric_service.activate_rubric(db, p, first.id, META)
    edited = await rubric_service.update_rubric(
        db, p, first.id, {"scoring_notes": "be strict"}, META
    )
    assert edited.id != first.id and edited.version == 2 and edited.status is RubricStatus.draft
    assert len(edited.criteria) == len(first.criteria)
    second = await rubric_service.activate_rubric(db, p, edited.id, META)
    assert second.status is RubricStatus.active
    reloaded = await rubric_service.get_rubric(db, p, first.id)
    assert reloaded.status is RubricStatus.archived


async def test_concurrent_activation_one_wins(
    sessionmaker: async_sessionmaker[AsyncSession], clean: None
) -> None:
    # FR-B-04: two concurrent activations -> one success, one 409, enforced by
    # the partial unique index rather than by a check in Python.
    async with sessionmaker() as setup:
        owner = await make_user(setup)
        job = await make_job(setup, owner)
        a = await make_rubric(setup, job, owner, status=RubricStatus.draft, version=1)
        b = await make_rubric(setup, job, owner, status=RubricStatus.draft, version=2)
        await setup.commit()
        p = principal(owner)

    async def activate(rubric_id):  # type: ignore[no-untyped-def]
        async with sessionmaker() as session:
            return await rubric_service.activate_rubric(session, p, rubric_id, META)

    results = await asyncio.gather(activate(a.id), activate(b.id), return_exceptions=True)
    outcomes = sorted(type(r).__name__ for r in results)
    # Both orders are legal outcomes of a race; what must never happen is two actives.
    assert outcomes in (["Conflict", "Rubric"], ["Rubric", "Rubric"])
    async with sessionmaker() as check:
        actives = [
            r
            for r in await rubric_service.list_rubrics(check, p, job.id)
            if r.status is RubricStatus.active
        ]
        assert len(actives) == 1
