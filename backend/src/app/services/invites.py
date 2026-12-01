"""Invites: single-purpose, bound to one application, expiring, revocable (FR-C-04)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import Application, InterviewInvite, Job, User
from app.deps import RequestMeta
from app.domain.enums import ApplicationStage, JobStatus
from app.errors import Conflict, NotFound
from app.security.invites import hash_invite_token, new_invite_token
from app.security.rbac import StaffPrincipal
from app.services import audit, mailer
from app.services.applications import get_visible_application
from app.services.jobs import active_rubric, get_visible_job

INVITABLE = {
    ApplicationStage.applied,
    ApplicationStage.invited,
    ApplicationStage.screening_in_progress,  # re-invite after an abandoned session
    ApplicationStage.pending_review,  # re-screen
}


async def issue_invite(
    db: AsyncSession,
    settings: Settings,
    principal: StaffPrincipal,
    application_id: uuid.UUID,
    meta: RequestMeta,
) -> tuple[InterviewInvite, str]:
    """Returns (row, raw token). The raw token exists only in this response."""
    application = await get_visible_application(db, principal, application_id, lock=True)
    job = await get_visible_job(db, principal, application.job_id)
    if job.status is not JobStatus.open and job.status is not JobStatus.paused:
        raise Conflict("invites can only be issued for an open or paused job")
    if await active_rubric(db, job.id) is None:
        raise Conflict("the job has no active rubric")
    if application.stage not in INVITABLE:
        raise Conflict(f"an application in {application.stage.value} cannot be invited")
    from app.services.interview_session import live_session_for  # avoids an import cycle

    if await live_session_for(db, application.id) is not None:
        raise Conflict("this candidate has an interview in progress")
    token = new_invite_token()
    invite = InterviewInvite(
        application_id=application.id,
        token_hash=hash_invite_token(token),
        expires_at=datetime.now(UTC) + timedelta(hours=settings.invite_ttl_hours),
        created_by=principal.user_id,
    )
    db.add(invite)
    previous = application.stage
    application.stage = ApplicationStage.invited
    await db.flush()
    audit.record(
        db,
        actor=principal,
        action="invite.issued",
        entity_type="invite",
        entity_id=invite.id,
        payload={"application_id": str(application.id), "from_stage": previous.value},
        meta=meta,
    )
    await db.commit()
    return invite, token


async def email_invite(
    db: AsyncSession, settings: Settings, invite: InterviewInvite, token: str
) -> str | None:
    """Send the link to the candidate's address, in the job's language.
    Returns the address when the relay accepted the message, else None: mail
    is off (no SMTP host) or the send failed, and the recruiter passes the
    link on by hand. Called right after issue_invite, while the raw token
    still exists in memory, and never through the queue (see services/mailer)."""
    application = await db.get(Application, invite.application_id)
    assert application is not None
    candidate = await db.get(User, application.candidate_user_id)
    job = await db.get(Job, application.job_id)
    if candidate is None or job is None:
        return None
    mail = mailer.invite_mail(
        to=candidate.email,
        name=candidate.full_name or "",
        job_title=job.title,
        link=f"{settings.public_app_url.rstrip('/')}/interview/{token}",
        language=job.interview_language.value,
        ttl_hours=settings.invite_ttl_hours,
    )
    return candidate.email if await mailer.send(settings, mail) else None


async def revoke_invite(
    db: AsyncSession, principal: StaffPrincipal, invite_id: uuid.UUID, meta: RequestMeta
) -> InterviewInvite:
    """EC-R-02: a live session continues; only future joins are blocked."""
    invite = await db.get(InterviewInvite, invite_id, with_for_update=True)
    if invite is None:
        raise NotFound("invite not found")
    await get_visible_application(db, principal, invite.application_id)  # visibility check
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(UTC)
        audit.record(
            db,
            actor=principal,
            action="invite.revoked",
            entity_type="invite",
            entity_id=invite.id,
            meta=meta,
        )
    await db.commit()
    return invite


async def list_invites(
    db: AsyncSession, principal: StaffPrincipal, application_id: uuid.UUID
) -> list[InterviewInvite]:
    await get_visible_application(db, principal, application_id)
    result = await db.execute(
        select(InterviewInvite)
        .where(InterviewInvite.application_id == application_id)
        .order_by(InterviewInvite.created_at.desc())
    )
    return list(result.scalars())
