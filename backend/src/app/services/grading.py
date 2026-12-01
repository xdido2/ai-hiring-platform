"""Grading runs: idempotent creation, execution, resume, failure (FR-E-01..10).

One run per (session, rubric, transcript checksum, prompt version): the key is
derived, not random, so enqueueing the same job three times yields one run
and one set of scores (FR-E-02, EC-C-03). A crashed or failed run resumes
from its checkpoint on retry (EC-C-04) with attempt + 1; a finished run is
returned as is (EC-C-05); a corrected transcript gets a new key and a new run,
and both stay visible (EC-C-06).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import GradingRun, InterviewSession, InterviewTurn
from app.domain.enums import GradingStatus, SessionStatus, TurnSpeaker
from app.graphs.grading.nodes import TranscriptChanged, transcript_checksum
from app.graphs.grading.state import GradingContext
from app.services import prompts

log = logging.getLogger("app.grading")


def idempotency_key(
    session_id: uuid.UUID, rubric_id: uuid.UUID, checksum: str, prompt_version: str
) -> str:
    return hashlib.sha256(
        f"{session_id}|{rubric_id}|{checksum}|{prompt_version}".encode()
    ).hexdigest()


async def ensure_run(
    db: AsyncSession, settings: Settings, session_id: uuid.UUID
) -> GradingRun | None:
    session = await db.get(InterviewSession, session_id)
    # Completed sessions are graded automatically; an abandoned one only when a
    # recruiter asks (EC-N-05), and the job is the same either way.
    if session is None or session.status not in (SessionStatus.completed, SessionStatus.abandoned):
        return None
    turns = list(
        (
            await db.execute(
                select(InterviewTurn)
                .where(InterviewTurn.session_id == session.id)
                .order_by(InterviewTurn.turn_index)
            )
        ).scalars()
    )
    if not any(t.speaker is TurnSpeaker.candidate and t.text for t in turns):
        log.info(
            "no candidate speech; nothing to grade", extra={"session_id": str(session_id)}
        )  # EC-D-06
        return None
    checksum = transcript_checksum(turns)
    version = prompts.GRADING_PROMPT_VERSION
    key = idempotency_key(session.id, session.rubric_id, checksum, version)
    run = (
        await db.execute(select(GradingRun).where(GradingRun.idempotency_key == key))
    ).scalar_one_or_none()
    if run is not None:
        return run
    run_id = uuid.uuid4()
    run = GradingRun(
        id=run_id,
        session_id=session.id,
        rubric_id=session.rubric_id,
        idempotency_key=key,
        thread_id=f"grading:{run_id}",
        transcript_checksum=checksum,
        prompt_version=version,
        temperature=settings.grading_temperature,
        seed=settings.grading_seed,
    )
    db.add(run)
    try:
        await db.commit()
    except IntegrityError:
        # Same key raced us (then reuse theirs), or another run for this
        # session is still in flight (one in-flight run per session).
        await db.rollback()
        return (
            await db.execute(select(GradingRun).where(GradingRun.idempotency_key == key))
        ).scalar_one_or_none()
    return run


async def run_grading(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    graph: Any,
    session_id: uuid.UUID,
) -> GradingRun | None:
    async with sessionmaker() as db:
        run = await ensure_run(db, settings, session_id)
        if run is None:
            return None
        if run.status in (GradingStatus.succeeded, GradingStatus.awaiting_review):
            return run  # nothing to do: never a second scorecard for the same input
        if run.status is GradingStatus.failed:
            run.attempt += 1
        if run.started_at is not None and run.status is GradingStatus.running:
            run.attempt += 1  # a worker died mid-run: this is the retry
        run.status = GradingStatus.running
        run.started_at = run.started_at or datetime.now(UTC)
        run.error = None
        await db.commit()
        run_id, thread_id = run.id, run.thread_id
    return await _execute(sessionmaker, providers, settings, graph, run_id, thread_id, resume=None)


async def resume_after_review(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    graph: Any,
    run_id: uuid.UUID,
    decision_id: uuid.UUID,
) -> GradingRun | None:
    async with sessionmaker() as db:
        run = await db.get(GradingRun, run_id)
        if run is None or run.status is not GradingStatus.awaiting_review:
            return run
        thread_id = run.thread_id
    return await _execute(
        sessionmaker,
        providers,
        settings,
        graph,
        run_id,
        thread_id,
        resume={"decision_id": str(decision_id)},
    )


async def _execute(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    graph: Any,
    run_id: uuid.UUID,
    thread_id: str | None,
    *,
    resume: dict[str, Any] | None,
) -> GradingRun | None:
    config = {"configurable": {"thread_id": thread_id}}
    context = GradingContext(sessionmaker=sessionmaker, providers=providers, settings=settings)
    try:
        snapshot = await graph.aget_state(config)
        if resume is not None:
            graph_input: Any = Command(resume=resume)
        elif snapshot.next:
            graph_input = None  # resume from the checkpoint: finished criteria are not redone
        else:
            graph_input = {"run_id": str(run_id)}
        await graph.ainvoke(graph_input, config, context=context, durability="sync")
    except Exception as error:
        # FR-E-10: a failed run shows why and is retryable without manual DB work.
        reason = (
            str(error)
            if isinstance(error, TranscriptChanged)
            else f"{type(error).__name__}: {error}"[:500]
        )
        log.warning("grading failed", extra={"run_id": str(run_id), "error": type(error).__name__})
        async with sessionmaker() as db:
            run = await db.get(GradingRun, run_id, with_for_update=True)
            if run is not None:
                run.status = GradingStatus.failed
                run.error = reason
                run.finished_at = datetime.now(UTC)
                await db.commit()
            return run
    async with sessionmaker() as db:
        return await db.get(GradingRun, run_id)
