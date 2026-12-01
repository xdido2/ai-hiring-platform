"""Interview session lifecycle: start, connect, heartbeat, disconnect, end, reap.

Idempotency and concurrency live here (sequences §2, §4):
- the invite is exchanged for a session credential (FR-C-05), never used on
  the socket itself;
- the cap is checked before any row exists and the invite is consumed only
  after the row is written (FR-D-13, EC-C-01);
- "one live session per application" is the partial unique index, so a
  double-click loses in the database, not in a Python check (EC-N-04);
- "one socket per session" is the Redis lock (EC-N-03).

Status mapping where the docs leave a gap (deviations #4, #5, #6):
completed + end_reason for every normal or forced end (candidate_left,
error, aborted_by_recruiter); abandoned/timeout when the grace window runs
out; expired for a pending row that never connected.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from arq.connections import ArqRedis
from redis.asyncio import Redis
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import Application, InterviewInvite, InterviewSession, InterviewTurn, Job
from app.deps import RequestMeta
from app.domain.enums import (
    LIVE_SESSION_STATUSES,
    ApplicationStage,
    InterviewLanguage,
    InterviewMode,
    JobStatus,
    SessionEndReason,
    SessionStatus,
    TurnSpeaker,
)
from app.errors import AppError, Conflict, Gone, NotFound, ServiceUnavailable, Unprocessable
from app.security.invites import hash_invite_token
from app.security.rbac import StaffPrincipal
from app.security.tokens import issue_session_token
from app.services import audit, capacity
from app.services.applications import get_visible_application
from app.services.jobs import active_rubric

log = logging.getLogger("app.session")

PROVIDER_NAME = "Zehnmind"
CONSENT_VERSION = "consent-v1"

# FR-C-07 / FAIR-23: the consent text names the AI, the recording, the
# transcription by a named third-party processor, the duration and the human
# decision. The test asserts these elements are present.
CONSENT_TEXT = {
    "en": (
        "This is an interview with an AI interviewer. It is recorded, and your speech is transcribed by "
        f"a third-party provider, {PROVIDER_NAME}. It takes up to {{minutes}} minutes. The AI does not decide: "
        "a person on the hiring team reviews the interview and makes the decision. You can switch to text "
        "at any time and ask for any question to be repeated."
    ),
    "ru": (
        "Это интервью с ИИ-интервьюером. Оно записывается, а ваша речь расшифровывается сторонним "
        f"провайдером {PROVIDER_NAME}. Длительность — до {{minutes}} минут. Решение принимает не ИИ, а человек "
        "из команды найма. В любой момент можно перейти на текст и попросить повторить вопрос."
    ),
    "uz": (
        "Bu sun'iy intellekt suhbatdoshi bilan suhbat. U yozib olinadi, nutqingiz esa uchinchi tomon "
        f"provayderi {PROVIDER_NAME} tomonidan matnga o'giriladi. Davomiyligi {{minutes}} daqiqagacha. Qarorni "
        "sun'iy intellekt emas, balki yollash jamoasidagi inson qabul qiladi. Istalgan payt matnga o'tishingiz "
        "va savolni takrorlashni so'rashingiz mumkin."
    ),
}


class SessionClosed(AppError):
    status_code = 410
    code = "session_closed"


class AlreadyOpen(AppError):
    status_code = 409
    code = "already_open"


@dataclass(frozen=True)
class InviteContext:
    invite: InterviewInvite
    application: Application
    job: Job


@dataclass(frozen=True)
class StartResult:
    # Plain values, not the ORM row: the row is expired by the time the
    # handler reads it on the resume path.
    session_id: uuid.UUID
    mode: InterviewMode
    token: str
    token_ttl_sec: int
    resumed: bool


def _now() -> datetime:
    return datetime.now(UTC)


def offset_ms(session: InterviewSession, at: datetime | None = None) -> int:
    """Milliseconds from session start, by the server's clock only (EC-N-11)."""
    if session.started_at is None:
        return 0
    return max(0, int(((at or _now()) - session.started_at).total_seconds() * 1000))


def session_token_ttl(settings: Settings, session: InterviewSession) -> int:
    return session.max_duration_sec + settings.resume_grace_sec + settings.session_token_margin_sec


# ------------------------------------------------------------------ invites


async def resolve_invite(db: AsyncSession, token: str, *, lock: bool = False) -> InviteContext:
    query = select(InterviewInvite).where(InterviewInvite.token_hash == hash_invite_token(token))
    if lock:
        query = query.with_for_update()
    invite = (await db.execute(query)).scalar_one_or_none()
    if invite is None:
        raise NotFound("invite not found")
    if invite.revoked_at is not None:
        raise Gone("this invite was revoked")
    if invite.expires_at <= _now() and invite.consumed_at is None:
        raise Gone("this invite has expired")
    application = await db.get(Application, invite.application_id)
    job = await db.get(Job, application.job_id) if application else None
    if application is None or job is None:
        raise NotFound("invite not found")
    return InviteContext(invite, application, job)


async def live_session_for(db: AsyncSession, application_id: uuid.UUID) -> InterviewSession | None:
    result = await db.execute(
        select(InterviewSession).where(
            InterviewSession.application_id == application_id,
            InterviewSession.status.in_(LIVE_SESSION_STATUSES),
        )
    )
    return result.scalar_one_or_none()


async def preflight(db: AsyncSession, token: str) -> dict[str, object]:
    context = await resolve_invite(db, token)
    if (
        context.invite.consumed_at is not None
        and await live_session_for(db, context.application.id) is None
    ):
        raise Gone("this interview has already ended")  # EC-N-06: no restart
    job = context.job
    minutes = max(1, job.max_duration_sec // 60)
    language = job.interview_language.value
    return {
        "job_title": job.title,
        "interview_language": language,
        "interview_mode": job.interview_mode.value,
        "max_duration_min": minutes,
        "consent_text": CONSENT_TEXT[language].format(minutes=minutes),
        "consent_texts": {
            code: text.format(minutes=minutes) for code, text in CONSENT_TEXT.items()
        },
        "consent_version": CONSENT_VERSION,
        "processor": PROVIDER_NAME,
        "in_progress": context.invite.consumed_at is not None,
    }


# ------------------------------------------------------------------ start


async def start_session(
    db: AsyncSession,
    redis: Redis,
    providers: Providers,
    settings: Settings,
    *,
    token: str,
    consent: bool,
    mode: InterviewMode,
    meta: RequestMeta,
    language: InterviewLanguage | None = None,
) -> StartResult:
    if not consent:
        raise Unprocessable("explicit consent to recording and transcription is required")
    context = await resolve_invite(db, token, lock=True)
    invite, application, job = context.invite, context.application, context.job

    if invite.consumed_at is not None:
        # The resume path, not a fresh start: a consumed invite resolves to the
        # session it already started (schema.dbml interview_invites.consumed_at).
        live = await live_session_for(db, application.id)
        if live is None:
            await db.rollback()
            raise Gone("this interview has already ended")
        # Read what the token needs before the transaction ends: a rollback
        # expires every loaded attribute.
        ttl = session_token_ttl(settings, live)
        result = StartResult(
            live.id,
            live.effective_mode,
            issue_session_token(settings, live.id, ttl_sec=ttl),
            ttl,
            resumed=True,
        )
        await db.rollback()  # releases the invite row lock; nothing was written
        return result

    if job.status not in (JobStatus.open, JobStatus.paused):
        raise Gone("this position is no longer interviewing")
    rubric = await active_rubric(db, job.id)
    if rubric is None:
        raise ServiceUnavailable("this interview is not ready yet", code="not_ready")
    if job.interview_mode is InterviewMode.text and mode is InterviewMode.voice:
        mode = InterviewMode.text  # a text-only job never captures audio

    # EC-S-10: a bad provider key answers 503 before a slot is taken or the
    # invite is consumed, so the link still works once the key is fixed.
    if mode is InterviewMode.voice and not await providers.gateway_healthy():
        raise ServiceUnavailable(
            "the interview service is temporarily unavailable", code="provider_unavailable"
        )

    session_id = uuid.uuid4()
    if not await capacity.acquire_slot(
        redis, session_id, cap=settings.live_session_cap, ttl_sec=settings.pending_session_ttl_sec
    ):
        # FR-D-13: no row, invite untouched, a clean retry message.
        raise ServiceUnavailable(
            "all interview rooms are busy right now, please retry in a minute",
            retry_after=60,
            code="capacity",
        )
    try:
        session = InterviewSession(
            id=session_id,
            application_id=application.id,
            rubric_id=rubric.id,
            status=SessionStatus.pending,
            consent_at=_now(),
            thread_id=f"interview:{session_id}",
            # The candidate may pick the interview language (uz/ru/en); STT,
            # TTS and every prompt read it from the session, not the job.
            language=language or job.interview_language,
            mode=job.interview_mode,
            effective_mode=mode,
            max_turns=job.max_turns,
            max_duration_sec=job.max_duration_sec,
        )
        db.add(session)
        await db.flush()
        invite.consumed_at = _now()
        if application.stage is ApplicationStage.invited:
            application.stage = ApplicationStage.screening_in_progress
        audit.record(
            db,
            actor=None,
            action="invite.consumed",
            entity_type="invite",
            entity_id=invite.id,
            payload={
                "session_id": str(session_id),
                "consent_version": CONSENT_VERSION,
                "mode": mode.value,
                "language": (language or job.interview_language).value,
            },
            meta=meta,
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        await capacity.release_slot(redis, session_id)
        raise AlreadyOpen("an interview for this application is already open") from None
    except BaseException:
        await db.rollback()
        await capacity.release_slot(redis, session_id)
        raise
    ttl = session_token_ttl(settings, session)
    return StartResult(
        session.id,
        session.effective_mode,
        issue_session_token(settings, session.id, ttl_sec=ttl),
        ttl,
        resumed=False,
    )


# ------------------------------------------------------------------ connection


async def connect(
    db: AsyncSession, redis: Redis, settings: Settings, session_id: uuid.UUID, owner: str
) -> tuple[InterviewSession, bool]:
    """Returns (session, is_reconnect). Raises SessionClosed (4410) or AlreadyOpen (4409)."""
    session = await db.get(InterviewSession, session_id, with_for_update=True)
    if session is None or session.status not in LIVE_SESSION_STATUSES:
        await db.rollback()
        raise SessionClosed("this interview has ended")
    now = _now()
    if (
        session.status is SessionStatus.disconnected
        and session.last_activity_at is not None
        and session.last_activity_at < now - timedelta(seconds=settings.resume_grace_sec)
    ):
        await db.rollback()
        raise SessionClosed(
            "the time to rejoin has passed; the hiring team has been notified"
        )  # EC-N-06
    if not await capacity.take_lock(
        redis, session.id, owner, ttl_sec=settings.session_lock_ttl_sec
    ):
        await db.rollback()
        raise AlreadyOpen("this interview is already open in another tab or device")
    try:
        is_reconnect = session.started_at is not None
        session.status = SessionStatus.active
        session.started_at = session.started_at or now
        session.last_activity_at = now
        if is_reconnect:
            session.reconnect_count += 1
            await add_turn(
                db,
                session,
                TurnSpeaker.system,
                "candidate rejoined",
                started_ms=offset_ms(session, now),
                flags={"resumed": True},
            )  # EC-N-02
        await db.commit()
    except BaseException:
        await db.rollback()
        await capacity.release_lock(redis, session.id, owner)
        raise
    await capacity.renew_slot(redis, session.id, ttl_sec=settings.idle_timeout_sec * 2)
    return session, is_reconnect


async def heartbeat(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    settings: Settings,
    session_id: uuid.UUID,
    owner: str,
) -> bool:
    if not await capacity.renew_lock(
        redis, session_id, owner, ttl_sec=settings.session_lock_ttl_sec
    ):
        return False  # someone else owns the session now: this socket must close
    await capacity.renew_slot(redis, session_id, ttl_sec=settings.idle_timeout_sec * 2)
    async with sessionmaker() as db:
        await db.execute(
            update(InterviewSession)
            .where(
                InterviewSession.id == session_id, InterviewSession.status == SessionStatus.active
            )
            .values(last_activity_at=_now())
        )
        await db.commit()
    return True


async def disconnect(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    settings: Settings,
    session_id: uuid.UUID,
    owner: str,
) -> None:
    """EC-N-01: the checkpoint is untouched; only status and the lock change.
    The cap lease is kept for the grace window so the seat survives a refresh."""
    async with sessionmaker() as db:
        await db.execute(
            update(InterviewSession)
            .where(
                InterviewSession.id == session_id, InterviewSession.status == SessionStatus.active
            )
            .values(status=SessionStatus.disconnected, last_activity_at=_now())
        )
        await db.commit()
    await capacity.release_lock(redis, session_id, owner)
    async with sessionmaker() as db:
        session = await db.get(InterviewSession, session_id)
        if session is not None and session.status is SessionStatus.disconnected:
            await capacity.renew_slot(redis, session_id, ttl_sec=settings.resume_grace_sec + 30)


async def end_session(
    db: AsyncSession,
    redis: Redis,
    queue: ArqRedis | None,
    session_id: uuid.UUID,
    *,
    reason: SessionEndReason,
    status: SessionStatus = SessionStatus.completed,
    grade: bool = True,
) -> InterviewSession | None:
    session = await db.get(InterviewSession, session_id, with_for_update=True)
    if session is None or session.status not in LIVE_SESSION_STATUSES:
        await db.rollback()
        return session
    session.status = status
    session.end_reason = reason
    session.ended_at = _now()
    application = await db.get(Application, session.application_id, with_for_update=True)
    if application is not None and application.stage is ApplicationStage.screening_in_progress:
        # The recruiter's queue. Never a rejection: an abandoned or stopped
        # interview is not a failed one (FR-D-11, FAIR-12).
        application.stage = (
            ApplicationStage.invited
            if status is SessionStatus.expired
            else ApplicationStage.pending_review
        )
    await db.commit()
    await capacity.release_slot(redis, session.id)
    if queue is not None:
        await queue.enqueue_job(
            "finalize_recording", str(session.id), _job_id=f"finalize:{session.id}"
        )
        if grade and status is SessionStatus.completed:
            await queue.enqueue_job("grade_session", str(session.id), _job_id=f"grade:{session.id}")
    log.info(
        "session ended",
        extra={"session_id": str(session.id), "reason": reason.value, "status": status.value},
    )
    return session


async def abort_session(
    db: AsyncSession,
    redis: Redis,
    queue: ArqRedis,
    principal: StaffPrincipal,
    session_id: uuid.UUID,
    reason: str,
    meta: RequestMeta,
) -> InterviewSession:
    """EC-R-01: the candidate is told the team ended it; the action is audited."""
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise NotFound("session not found")
    await get_visible_application(db, principal, session.application_id)
    if session.status not in LIVE_SESSION_STATUSES:
        raise Conflict("this session has already ended")
    audit.record(
        db,
        actor=principal,
        action="session.aborted",
        entity_type="session",
        entity_id=session.id,
        payload={"reason": reason},
        meta=meta,
    )
    await db.commit()
    ended = await end_session(
        db, redis, queue, session.id, reason=SessionEndReason.aborted_by_recruiter
    )
    await redis.publish(capacity.control_channel(session.id), json.dumps({"action": "abort"}))
    assert ended is not None
    return ended


# ------------------------------------------------------------------ turns


async def add_turn(
    db: AsyncSession,
    session: InterviewSession,
    speaker: TurnSpeaker,
    text: str | None,
    *,
    started_ms: int,
    ended_ms: int | None = None,
    **fields: object,
) -> InterviewTurn:
    """turn_index is allocated while holding the session row lock, so every
    writer of a session's turns serializes on the same row in the same order
    (no deadlock on uq_turn_index), and uq_turn_index makes a retried write
    fail instead of producing two turn 7s."""
    await db.execute(
        select(InterviewSession.id).where(InterviewSession.id == session.id).with_for_update()
    )
    next_index = (
        await db.execute(
            select(func.coalesce(func.max(InterviewTurn.turn_index), -1) + 1).where(
                InterviewTurn.session_id == session.id
            )
        )
    ).scalar_one()
    turn = InterviewTurn(
        session_id=session.id,
        turn_index=int(next_index),
        speaker=speaker,
        text=text,
        started_ms=started_ms,
        ended_ms=ended_ms if ended_ms is not None else started_ms,
        **fields,
    )
    db.add(turn)
    await db.flush()
    return turn


async def transcript(db: AsyncSession, session_id: uuid.UUID) -> list[InterviewTurn]:
    result = await db.execute(
        select(InterviewTurn)
        .where(InterviewTurn.session_id == session_id)
        .order_by(InterviewTurn.turn_index)
    )
    return list(result.scalars())


# ------------------------------------------------------------------ reaper


async def reap(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    queue: ArqRedis | None,
    settings: Settings,
) -> dict[str, int]:
    """The reaper job (deviation #4):
    1. `active` with no frame or heartbeat for idle_timeout and no lock -> `disconnected`
       (the API died, or the socket vanished without a close);
    2. `disconnected` past the grace window -> `abandoned` / timeout, recording
       finalized, grading NOT queued (EC-N-05), stage back to the recruiter;
    3. `pending` never connected within pending_session_ttl -> `expired` (EC-B-12).
    Each step frees the cap slot it was holding."""
    now = _now()
    counts = {"disconnected": 0, "abandoned": 0, "expired": 0}
    async with sessionmaker() as db:
        idle = (
            (
                await db.execute(
                    select(InterviewSession.id).where(
                        InterviewSession.status == SessionStatus.active,
                        InterviewSession.last_activity_at
                        < now - timedelta(seconds=settings.idle_timeout_sec),
                    )
                )
            )
            .scalars()
            .all()
        )
        for session_id in idle:
            if await capacity.is_locked(redis, session_id):
                continue
            await db.execute(
                update(InterviewSession)
                .where(
                    InterviewSession.id == session_id,
                    InterviewSession.status == SessionStatus.active,
                )
                .values(status=SessionStatus.disconnected)
            )
            await capacity.renew_slot(redis, session_id, ttl_sec=settings.resume_grace_sec + 30)
            counts["disconnected"] += 1
        await db.commit()

        stale = (
            (
                await db.execute(
                    select(InterviewSession.id).where(
                        InterviewSession.status == SessionStatus.disconnected,
                        InterviewSession.last_activity_at
                        < now - timedelta(seconds=settings.resume_grace_sec),
                    )
                )
            )
            .scalars()
            .all()
        )
        for session_id in stale:
            ended = await end_session(
                db,
                redis,
                queue,
                session_id,
                reason=SessionEndReason.timeout,
                status=SessionStatus.abandoned,
                grade=False,
            )
            if ended is not None:
                audit.record(
                    db,
                    actor=None,
                    action="session.abandoned",
                    entity_type="session",
                    entity_id=session_id,
                )
                await db.commit()
                counts["abandoned"] += 1

        never_started = (
            (
                await db.execute(
                    select(InterviewSession.id).where(
                        InterviewSession.status == SessionStatus.pending,
                        InterviewSession.created_at
                        < now - timedelta(seconds=settings.pending_session_ttl_sec),
                    )
                )
            )
            .scalars()
            .all()
        )
        for session_id in never_started:
            await end_session(
                db,
                redis,
                None,
                session_id,
                reason=SessionEndReason.timeout,
                status=SessionStatus.expired,
                grade=False,
            )
            counts["expired"] += 1
    return counts
