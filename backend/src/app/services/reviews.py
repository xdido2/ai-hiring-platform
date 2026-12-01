"""The human decision gate (FR-F-01..03) and verdict overrides (FR-F-02).

This module is the only writer of `shortlisted` and `rejected`, and it
writes them in the same transaction as a `review_decisions` row with an
actor and a reason. The AI never writes a terminal stage (SEC-19).
"""

from __future__ import annotations

import uuid

from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CriterionOverride,
    CriterionScore,
    GradingRun,
    InterviewSession,
    ReviewDecisionRow,
)
from app.deps import RequestMeta
from app.domain.enums import (
    ApplicationStage,
    CriterionVerdict,
    GradingRecommendation,
    GradingStatus,
    ReviewDecision,
)
from app.domain.lifecycle import application_transition_actor
from app.errors import Conflict, NotFound, Unprocessable
from app.security.rbac import StaffPrincipal
from app.services import audit
from app.services.applications import get_visible_application

D = ReviewDecision
R = GradingRecommendation


def _target(decision: ReviewDecision, run: GradingRun | None) -> ApplicationStage:
    if decision in (D.shortlist, D.override_advance):
        return ApplicationStage.shortlisted
    if decision in (D.reject, D.override_reject):
        return ApplicationStage.rejected
    # approve_ai: accept the recommendation, which must be a clear one.
    if run is None or run.recommendation is None:
        raise Unprocessable("approve_ai needs a scorecard with a recommendation")
    if run.recommendation is R.borderline:
        raise Unprocessable("a borderline recommendation needs an explicit shortlist or reject")
    return (
        ApplicationStage.shortlisted
        if run.recommendation is R.advance
        else ApplicationStage.rejected
    )


async def decide(
    db: AsyncSession,
    queue: ArqRedis | None,
    principal: StaffPrincipal,
    application_id: uuid.UUID,
    *,
    decision: ReviewDecision,
    reason: str,
    grading_run_id: uuid.UUID | None,
    meta: RequestMeta,
) -> ReviewDecisionRow:
    if not reason.strip():
        raise Unprocessable("a decision needs a reason")  # also NOT NULL in the table
    application = await get_visible_application(db, principal, application_id, lock=True)
    run: GradingRun | None = None
    if grading_run_id is not None:
        run = await db.get(GradingRun, grading_run_id)
        session = await db.get(InterviewSession, run.session_id) if run else None
        if run is None or session is None or session.application_id != application.id:
            raise NotFound("grading run not found")
    if decision in (D.override_advance, D.override_reject, D.approve_ai) and run is None:
        raise Unprocessable(f"{decision.value} refers to a scorecard; pass grading_run_id")
    target = _target(decision, run)
    if application_transition_actor(application.stage, target) != "decision":
        raise Conflict(f"cannot decide {target.value} from {application.stage.value}")
    row = ReviewDecisionRow(
        application_id=application.id,
        grading_run_id=run.id if run else None,
        reviewer_user_id=principal.user_id,
        decision=decision,
        previous_stage=application.stage,
        new_stage=target,
        reason=reason.strip()[:2000],
    )
    db.add(row)
    previous = application.stage
    application.stage = target
    await db.flush()
    audit.record(
        db,
        actor=principal,
        action="application.stage_changed",
        entity_type="application",
        entity_id=application.id,
        payload={
            "from": previous.value,
            "to": target.value,
            "decision": decision.value,
            "decision_id": str(row.id),
        },
        meta=meta,
    )
    await db.commit()
    if run is not None and run.status is GradingStatus.awaiting_review and queue is not None:
        # The interrupted grading graph continues to `apply_decision` (deviation #10).
        await queue.enqueue_job(
            "resume_grading", str(run.id), str(row.id), _job_id=f"resume:{run.id}"
        )
    return row


async def override_verdict(
    db: AsyncSession,
    principal: StaffPrincipal,
    score_id: uuid.UUID,
    *,
    verdict: CriterionVerdict,
    reason: str,
    meta: RequestMeta,
) -> CriterionOverride:
    """FR-F-02: the AI verdict stays as it was; the override sits next to it."""
    score = await db.get(CriterionScore, score_id)
    run = await db.get(GradingRun, score.grading_run_id) if score else None
    session = await db.get(InterviewSession, run.session_id) if run else None
    if score is None or session is None:
        raise NotFound("score not found")
    await get_visible_application(db, principal, session.application_id)
    if not reason.strip():
        raise Unprocessable("an override needs a reason")
    override = CriterionOverride(
        criterion_score_id=score.id,
        reviewer_user_id=principal.user_id,
        verdict=verdict,
        reason=reason.strip()[:2000],
    )
    db.add(override)
    await db.flush()
    audit.record(
        db,
        actor=principal,
        action="score.overridden",
        entity_type="criterion_score",
        entity_id=score.id,
        payload={"ai_verdict": score.verdict.value, "override": verdict.value},
        meta=meta,
    )
    await db.commit()
    return override


async def decisions_for(db: AsyncSession, application_id: uuid.UUID) -> list[ReviewDecisionRow]:
    result = await db.execute(
        select(ReviewDecisionRow)
        .where(ReviewDecisionRow.application_id == application_id)
        .order_by(ReviewDecisionRow.created_at.desc())
    )
    return list(result.scalars())
