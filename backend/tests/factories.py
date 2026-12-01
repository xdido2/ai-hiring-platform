"""Small builders for test data, so each test states only what it is about."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, Rubric, RubricCriterion, User
from app.deps import RequestMeta
from app.domain.enums import (
    CriterionKind,
    InterviewLanguage,
    InterviewMode,
    JobStatus,
    RubricStatus,
    UserRole,
)
from app.security.password import hash_password
from app.security.rbac import StaffPrincipal

META = RequestMeta(ip="127.0.0.1", user_agent="pytest")

DEFAULT_CRITERIA: list[dict[str, Any]] = [
    {
        "code": "async_python",
        "title": "Async Python",
        "description": "Explains asyncio event loop, tasks and awaiting I/O with a real example.",
        "kind": CriterionKind.required_skill,
        "weight": Decimal("0.5"),
        "probe_hint": "Tell me about a service you built with asyncio and FastAPI",
    },
    {
        "code": "db_migrations",
        "title": "Database migrations",
        "description": "Has run schema migrations in production with Alembic and handled rollback.",
        "kind": CriterionKind.must_check_topic,
        "weight": Decimal("0.5"),
        "probe_hint": "How did you run PostgreSQL schema migrations with Alembic safely",
    },
    {
        "code": "blames_others",
        "title": "Blames others",
        "description": "Repeatedly blames teammates for failures without owning any part.",
        "kind": CriterionKind.red_flag,
        "weight": Decimal("0.1"),
        "probe_hint": None,
    },
]


async def make_user(
    db: AsyncSession,
    *,
    role: UserRole = UserRole.recruiter,
    email: str | None = None,
    password: str | None = "correct horse battery staple",  # noqa: S107  (test fixture)
) -> User:
    user = User(
        email=email or f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(password)
        if password and role is not UserRole.candidate
        else None,
        role=role,
        full_name=f"Test {role.value}",
    )
    db.add(user)
    await db.flush()
    return user


def principal(user: User) -> StaffPrincipal:
    return StaffPrincipal(user_id=user.id, role=user.role)


async def make_job(
    db: AsyncSession,
    owner: User,
    *,
    status: JobStatus = JobStatus.draft,
    max_turns: int = 8,
    max_duration_sec: int = 900,
    mode: InterviewMode = InterviewMode.text,
    language: InterviewLanguage = InterviewLanguage.en,
) -> Job:
    job = Job(
        title="Backend Python Engineer",
        description="Build async APIs with FastAPI and PostgreSQL.",
        interview_language=language,
        interview_mode=mode,
        max_turns=max_turns,
        max_duration_sec=max_duration_sec,
        created_by=owner.id,
        status=status,
    )
    db.add(job)
    await db.flush()
    return job


async def make_rubric(
    db: AsyncSession,
    job: Job,
    owner: User,
    *,
    status: RubricStatus = RubricStatus.active,
    criteria: list[dict[str, Any]] | None = None,
    version: int = 1,
) -> Rubric:
    rubric = Rubric(
        job_id=job.id,
        version=version,
        status=status,
        created_by=owner.id,
        pass_threshold=Decimal("0.6"),
    )
    db.add(rubric)
    await db.flush()
    for index, item in enumerate(criteria or DEFAULT_CRITERIA):
        db.add(RubricCriterion(rubric_id=rubric.id, order_index=index, **item))
    await db.flush()
    return rubric
