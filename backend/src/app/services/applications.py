"""Applications: public apply with a CV, bulk import, recruiter stage moves."""

from __future__ import annotations

import base64
import csv
import io
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from arq.connections import ArqRedis
from sqlalchemy import Select, and_, func, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage.base import ObjectStorage
from app.config import Settings
from app.db.models import Application, Document, GradingRun, InterviewSession, Job, User
from app.deps import RequestMeta
from app.domain.enums import (
    ApplicationSource,
    ApplicationStage,
    DocumentKind,
    GradingStatus,
    JobStatus,
    TrustLevel,
    UserRole,
)
from app.domain.lifecycle import application_transition_actor
from app.errors import Conflict, NotFound, Unprocessable
from app.security.rbac import StaffPrincipal
from app.services import audit
from app.services.documents import enqueue_ingestion, store_document, validate_bytes
from app.services.jobs import get_visible_job, visible_jobs


@dataclass(frozen=True)
class ApplyResult:
    application: Application
    job: Job
    created: bool


async def _candidate_user(db: AsyncSession, email: str, full_name: str) -> User:
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, full_name=full_name, role=UserRole.candidate, password_hash=None)
        db.add(user)
        await db.flush()
        return user
    if user.role is not UserRole.candidate or not user.is_active:
        # Generic on purpose: no hint that this address belongs to staff.
        raise Unprocessable("this email cannot be used to apply")
    return user


async def apply(
    db: AsyncSession,
    storage: ObjectStorage,
    queue: ArqRedis,
    settings: Settings,
    *,
    job_id: uuid.UUID,
    email: str,
    full_name: str,
    cv: bytes,
    filename: str,
) -> ApplyResult:
    """FR-C-01. Spends no AI budget in the request (SEC-24): the CV is stored
    and ingestion is queued; parsing and analysis happen in the worker."""
    job = await db.get(Job, job_id)
    if job is None or job.status is not JobStatus.open:
        # Paused and closed jobs take no new applications (domain-study §4.1);
        # both look like "not found" to the public.
        raise NotFound("job not found or not accepting applications")
    user = await _candidate_user(db, email, full_name)
    _, checksum = validate_bytes(cv, limit=settings.cv_max_bytes)  # 413/415 before any write
    existing = (
        await db.execute(
            select(Application).where(
                Application.job_id == job.id, Application.candidate_user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        previous = (
            await db.get(Document, existing.resume_document_id)
            if existing.resume_document_id
            else None
        )
        # Nothing was written on this path (the user row already existed), so
        # there is nothing to roll back, and rolling back would expire the
        # objects returned below.
        if previous is not None and previous.checksum_sha256 == checksum:
            return ApplyResult(existing, job, created=False)  # a double-submitted form
        raise Conflict("you have already applied to this job")
    stored = await store_document(
        db,
        storage,
        settings,
        data=cv,
        filename=filename,
        kind=DocumentKind.resume,
        trust_level=TrustLevel.untrusted,  # for the life of the row (security §5)
        job_id=None,
        uploaded_by=user.id,
        limit=settings.cv_max_bytes,
    )
    application = Application(
        job_id=job.id,
        candidate_user_id=user.id,
        resume_document_id=stored.document.id,
        source=ApplicationSource.self_apply,
    )
    db.add(application)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise Conflict("you have already applied to this job") from None
    audit.record(
        db,
        actor=None,
        action="application.created",
        entity_type="application",
        entity_id=application.id,
    )
    await db.commit()
    if stored.created:
        await enqueue_ingestion(queue, stored.document.id)
    return ApplyResult(application, job, created=True)


async def import_bulk(
    db: AsyncSession,
    principal: StaffPrincipal,
    job_id: uuid.UUID,
    csv_bytes: bytes,
    meta: RequestMeta,
) -> list[Application]:
    """FR-C-02 (C): `email,full_name` rows -> applications with source=bulk_import, no CV yet."""
    job = await get_visible_job(db, principal, job_id)
    if job.status is JobStatus.closed:
        raise Conflict("a closed job cannot receive candidates")
    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig")))
    if not reader.fieldnames or not {"email", "full_name"} <= set(reader.fieldnames):
        raise Unprocessable("CSV needs the columns email,full_name")
    created: list[Application] = []
    for row in reader:
        email, name = (row.get("email") or "").strip(), (row.get("full_name") or "").strip()
        if not email or "@" not in email or not name:
            continue
        user = await _candidate_user(db, email, name)
        exists = (
            await db.execute(
                select(Application.id).where(
                    Application.job_id == job.id, Application.candidate_user_id == user.id
                )
            )
        ).first()
        if exists:
            continue
        application = Application(
            job_id=job.id, candidate_user_id=user.id, source=ApplicationSource.bulk_import
        )
        db.add(application)
        created.append(application)
    await db.flush()
    audit.record(
        db,
        actor=principal,
        action="application.bulk_imported",
        entity_type="job",
        entity_id=job.id,
        payload={"count": len(created)},
        meta=meta,
    )
    await db.commit()
    return created


def visible_applications(principal: StaffPrincipal) -> Select[Application]:
    return select(Application).where(
        Application.job_id.in_(visible_jobs(principal).with_only_columns(Job.id))
    )


async def get_visible_application(
    db: AsyncSession, principal: StaffPrincipal, application_id: uuid.UUID, *, lock: bool = False
) -> Application:
    query = visible_applications(principal).where(Application.id == application_id)
    if lock:
        query = query.with_for_update(of=Application)
    application = (await db.execute(query)).scalar_one_or_none()
    if application is None:
        raise NotFound("application not found")
    return application


async def change_stage(
    db: AsyncSession,
    principal: StaffPrincipal,
    application_id: uuid.UUID,
    target: ApplicationStage,
    reason: str | None,
    meta: RequestMeta,
) -> Application:
    """Recruiter-driven, non-terminal moves only (re-invite, re-screen).
    Terminal stages go through services/reviews.py with a decision row (FR-F-01)."""
    application = await get_visible_application(db, principal, application_id, lock=True)
    actor = application_transition_actor(application.stage, target)
    if actor == "decision":
        raise Conflict("shortlisted and rejected require a review decision")
    if actor != "recruiter":
        raise Conflict(
            f"cannot move an application from {application.stage.value} to {target.value}"
        )
    previous = application.stage
    application.stage = target
    audit.record(
        db,
        actor=principal,
        action="application.stage_changed",
        entity_type="application",
        entity_id=application.id,
        payload={"from": previous.value, "to": target.value, "reason": reason},
        meta=meta,
    )
    await db.commit()
    return application


# ------------------------------------------------------------------ pipeline (FR-G-01)


def _encode_cursor(values: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values, default=str).encode()).decode()


def _decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        value: dict[str, Any] = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return value
    except (ValueError, json.JSONDecodeError):
        raise Unprocessable("invalid cursor") from None


@dataclass(frozen=True)
class PipelineRow:
    application: Application
    candidate_name: str
    overall_score: Decimal | None
    recommendation: str | None
    rubric_id: uuid.UUID | None
    grading_status: str | None
    session_status: str | None


async def stage_counts(
    db: AsyncSession, principal: StaffPrincipal, job_id: uuid.UUID
) -> dict[ApplicationStage, int]:
    """Per-stage totals for the pipeline tabs; one GROUP BY, no rows loaded."""
    await get_visible_job(db, principal, job_id)
    rows = await db.execute(
        select(Application.stage, func.count())
        .where(Application.job_id == job_id)
        .group_by(Application.stage)
    )
    return {stage: int(count) for stage, count in rows.all()}


async def pipeline(
    db: AsyncSession,
    principal: StaffPrincipal,
    job_id: uuid.UUID,
    *,
    stage: ApplicationStage | None,
    sort: str,
    cursor: str | None,
    limit: int,
) -> tuple[list[PipelineRow], str | None]:
    """Keyset pagination in SQL, so 150 applications never load client-side.

    The score comes from the latest finished run per session through a
    lateral join; sorting by score puts unscored candidates last.
    """
    await get_visible_job(db, principal, job_id)
    latest_session = (
        select(InterviewSession.id, InterviewSession.status)
        .where(InterviewSession.application_id == Application.id)
        .order_by(InterviewSession.created_at.desc())
        .limit(1)
        .lateral("latest_session")
    )
    latest_run = (
        select(
            GradingRun.overall_score,
            GradingRun.recommendation,
            GradingRun.rubric_id,
            GradingRun.status,
        )
        .where(
            GradingRun.session_id == latest_session.c.id,
            GradingRun.status.in_([GradingStatus.succeeded, GradingStatus.awaiting_review]),
        )
        .order_by(GradingRun.created_at.desc())
        .limit(1)
        .lateral("latest_run")
    )
    score = func.coalesce(latest_run.c.overall_score, -1)
    query = (
        select(
            Application,
            User.full_name,
            latest_run.c.overall_score,
            latest_run.c.recommendation,
            latest_run.c.rubric_id,
            latest_run.c.status,
            latest_session.c.status,
        )
        .join(User, User.id == Application.candidate_user_id)
        .outerjoin(latest_session, true())
        .outerjoin(latest_run, true())
        .where(Application.job_id == job_id)
    )
    if stage is not None:
        query = query.where(Application.stage == stage)
    after = _decode_cursor(cursor) if cursor else None
    if sort == "score":
        if after:
            s, created, ident = (
                Decimal(str(after["s"])),
                datetime.fromisoformat(after["c"]),
                uuid.UUID(after["i"]),
            )
            query = query.where(
                or_(
                    score < s,
                    and_(score == s, Application.created_at < created),
                    and_(score == s, Application.created_at == created, Application.id < ident),
                )
            )
        query = query.order_by(score.desc(), Application.created_at.desc(), Application.id.desc())
    else:
        if after:
            created, ident = datetime.fromisoformat(after["c"]), uuid.UUID(after["i"])
            query = query.where(
                or_(
                    Application.created_at < created,
                    and_(Application.created_at == created, Application.id < ident),
                )
            )
        query = query.order_by(Application.created_at.desc(), Application.id.desc())
    rows = (await db.execute(query.limit(limit + 1))).all()
    items = [
        PipelineRow(
            row[0],
            row[1],
            row[2],
            row[3].value if row[3] else None,
            row[4],
            row[5].value if row[5] else None,
            row[6].value if row[6] else None,
        )
        for row in rows[:limit]
    ]
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = _encode_cursor(
            {
                "s": str(last.overall_score if last.overall_score is not None else -1),
                "c": last.application.created_at.isoformat(),
                "i": str(last.application.id),
            }
        )
    return items, next_cursor
