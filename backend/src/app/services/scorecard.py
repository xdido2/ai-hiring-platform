"""Recruiter read models: scorecard, transcript, recording, decision record, comparison.

Every function starts from the principal's visible applications, so a
recruiter cannot read another recruiter's candidates by guessing ids (404).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage.base import ObjectStorage
from app.config import Settings
from app.db.models import (
    Application,
    CriterionOverride,
    CriterionScore,
    DocumentChunk,
    Evidence,
    GradingRun,
    InterviewSession,
    InterviewTurn,
    Rubric,
    RubricCriterion,
    RunHighlight,
    User,
)
from app.deps import RequestMeta
from app.domain.enums import RecordingStatus
from app.errors import Conflict, NotFound
from app.graphs.grading.nodes import transcript_checksum
from app.security.rbac import StaffPrincipal
from app.services import audit
from app.services.applications import get_visible_application
from app.services.reviews import decisions_for


async def latest_session(db: AsyncSession, application_id: uuid.UUID) -> InterviewSession | None:
    result = await db.execute(
        select(InterviewSession)
        .where(InterviewSession.application_id == application_id)
        .order_by(InterviewSession.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_run(db: AsyncSession, session_id: uuid.UUID) -> GradingRun | None:
    result = await db.execute(
        select(GradingRun)
        .where(GradingRun.session_id == session_id)
        .order_by(GradingRun.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _visible_session(
    db: AsyncSession, principal: StaffPrincipal, session_id: uuid.UUID
) -> InterviewSession:
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise NotFound("session not found")
    await get_visible_application(db, principal, session.application_id)
    return session


async def _turns(db: AsyncSession, session_id: uuid.UUID) -> list[InterviewTurn]:
    result = await db.execute(
        select(InterviewTurn)
        .where(InterviewTurn.session_id == session_id)
        .order_by(InterviewTurn.turn_index)
    )
    return list(result.scalars())


async def run_detail(db: AsyncSession, run: GradingRun) -> dict[str, Any]:
    criteria = {
        c.id: c
        for c in (
            await db.execute(
                select(RubricCriterion).where(RubricCriterion.rubric_id == run.rubric_id)
            )
        ).scalars()
    }
    scores = list(
        (
            await db.execute(select(CriterionScore).where(CriterionScore.grading_run_id == run.id))
        ).scalars()
    )
    score_ids = [s.id for s in scores]
    evidence_rows = (
        await db.execute(
            select(Evidence, InterviewTurn.turn_index, DocumentChunk.page_from)
            .outerjoin(InterviewTurn, InterviewTurn.id == Evidence.turn_id)
            .outerjoin(DocumentChunk, DocumentChunk.id == Evidence.document_chunk_id)
            .where(Evidence.criterion_score_id.in_(score_ids))
        )
    ).all()
    overrides = (
        await db.execute(
            select(CriterionOverride, User.full_name)
            .join(User, User.id == CriterionOverride.reviewer_user_id)
            .where(CriterionOverride.criterion_score_id.in_(score_ids))
            .order_by(CriterionOverride.created_at)
        )
    ).all()
    highlights = (
        await db.execute(
            select(RunHighlight)
            .where(RunHighlight.grading_run_id == run.id)
            .order_by(RunHighlight.kind, RunHighlight.order_index)
        )
    ).scalars()
    evidence_by_score: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for item, turn_index, page in evidence_rows:
        evidence_by_score.setdefault(item.criterion_score_id, []).append(
            {
                "id": item.id,
                "source": item.source,
                "quote": item.quote,
                "verification": item.verification,
                "turn_index": turn_index,
                "start_ms": item.start_ms,
                "end_ms": item.end_ms,
                "page": page,
                "match_score": item.match_score,
            }
        )
    latest_override: dict[uuid.UUID, dict[str, Any]] = {}
    for override, name in overrides:
        latest_override[override.criterion_score_id] = {
            "verdict": override.verdict,
            "reason": override.reason,
            "reviewer": name,
            "created_at": override.created_at,
        }
    rows = []
    for score in sorted(scores, key=lambda s: criteria[s.criterion_id].order_index):
        criterion = criteria[score.criterion_id]
        rows.append(
            {
                "score_id": score.id,
                "criterion_id": criterion.id,
                "code": criterion.code,
                "title": criterion.title,
                "kind": criterion.kind,
                "weight": criterion.weight,
                "ai_verdict": score.verdict,
                "score": score.score,
                "max_score": score.max_score,
                "confidence": score.confidence,
                "needs_review": score.needs_review,
                "rationale": score.rationale,
                "evidence": evidence_by_score.get(score.id, []),
                "override": latest_override.get(score.id),
            }
        )
    return {
        "run_id": run.id,
        "status": run.status,
        "attempt": run.attempt,
        "overall_score": run.overall_score,
        "recommendation": run.recommendation,
        "summary": run.summary,
        "error": run.error,
        "llm_model": run.llm_model,
        "prompt_version": run.prompt_version,
        "temperature": run.temperature,
        "seed": run.seed,
        "rubric_id": run.rubric_id,
        "transcript_checksum": run.transcript_checksum,
        "criteria": rows,
        "highlights": [
            {"kind": h.kind, "text": h.text, "criterion_score_id": h.criterion_score_id}
            for h in highlights
        ],
    }


async def scorecard(
    db: AsyncSession, principal: StaffPrincipal, application_id: uuid.UUID
) -> dict[str, Any]:
    application = await get_visible_application(db, principal, application_id)
    candidate = await db.get(User, application.candidate_user_id)
    session = await latest_session(db, application.id)
    run = await latest_run(db, session.id) if session else None
    detail = await run_detail(db, run) if run else None
    stale = False
    if run is not None and session is not None:
        # A scorecard for an older transcript is never shown as current (EC-D-05).
        stale = transcript_checksum(await _turns(db, session.id)) != run.transcript_checksum
    return {
        "application_id": application.id,
        "candidate_name": candidate.full_name if candidate else "",
        "stage": application.stage,
        "cv_profile": application.cv_profile,
        "probing_topics": application.probing_topics,
        "cv_match_score": application.cv_match_score,
        "session": None
        if session is None
        else {
            "id": session.id,
            "status": session.status,
            "end_reason": session.end_reason,
            "mode": session.mode,
            "effective_mode": session.effective_mode,
            "reconnect_count": session.reconnect_count,
            "recording_status": session.recording_status,
            "recording_duration_ms": session.recording_duration_ms,
            "turn_count": session.turn_count,
        },
        "run": detail,
        "stale": stale,
        "decisions": [
            {
                "decision": d.decision,
                "new_stage": d.new_stage,
                "reason": d.reason,
                "created_at": d.created_at,
                "reviewer_user_id": d.reviewer_user_id,
            }
            for d in await decisions_for(db, application.id)
        ],
    }


async def transcript_view(
    db: AsyncSession, principal: StaffPrincipal, session_id: uuid.UUID
) -> list[InterviewTurn]:
    await _visible_session(db, principal, session_id)
    return await _turns(db, session_id)


async def recording_url(
    db: AsyncSession,
    storage: ObjectStorage,
    settings: Settings,
    principal: StaffPrincipal,
    session_id: uuid.UUID,
    meta: RequestMeta,
) -> dict[str, Any]:
    """NFR-12: an expiring URL, never a public object; every access audited (FR-F-04)."""
    session = await _visible_session(db, principal, session_id)
    if session.recording_status is not RecordingStatus.ready or not session.recording_object_key:
        raise Conflict(f"the recording is not ready ({session.recording_status.value})")
    url = await storage.presigned_get(
        settings.bucket_audio,
        session.recording_object_key,
        ttl_sec=settings.presign_ttl_sec,
        download_name=f"interview-{session.id}.ogg",
        content_type="audio/ogg",
    )
    audit.record(
        db,
        actor=principal,
        action="recording.accessed",
        entity_type="session",
        entity_id=session.id,
        meta=meta,
    )
    await db.commit()
    return {
        "url": url,
        "expires_in": settings.presign_ttl_sec,
        "duration_ms": session.recording_duration_ms,
    }


async def decision_record(
    db: AsyncSession, principal: StaffPrincipal, application_id: uuid.UUID
) -> dict[str, Any]:
    """FR-F-06: rubric version, transcript, scores, evidence, decision, actor, in one path."""
    application = await get_visible_application(db, principal, application_id)
    session = await latest_session(db, application.id)
    run = await latest_run(db, session.id) if session else None
    rubric = await db.get(Rubric, run.rubric_id if run else session.rubric_id) if session else None
    decisions = await decisions_for(db, application.id)
    actors = {
        u.id: u.full_name
        for u in (
            await db.execute(
                select(User).where(User.id.in_([d.reviewer_user_id for d in decisions]))
            )
        ).scalars()
    }
    return {
        "application_id": application.id,
        "rubric": None
        if rubric is None
        else {"id": rubric.id, "version": rubric.version, "status": rubric.status},
        "transcript": []
        if session is None
        else [
            {
                "turn_index": t.turn_index,
                "speaker": t.speaker,
                "text": t.text,
                "started_ms": t.started_ms,
            }
            for t in await _turns(db, session.id)
        ],
        "scorecard": await run_detail(db, run) if run else None,
        "decisions": [
            {
                "decision": d.decision,
                "previous_stage": d.previous_stage,
                "new_stage": d.new_stage,
                "reason": d.reason,
                "reviewer": actors.get(d.reviewer_user_id),
                "grading_run_id": d.grading_run_id,
                "created_at": d.created_at,
            }
            for d in decisions
        ],
    }


async def application_brief(db: AsyncSession, application: Application) -> dict[str, Any]:
    candidate = await db.get(User, application.candidate_user_id)
    return {
        "candidate_name": candidate.full_name if candidate else "",
        "email": candidate.email if candidate else "",
    }
