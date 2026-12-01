"""Grading graph nodes.

Grading is evidence-first (FR-E-05..07, FAIR-01..06):
- one independent LLM call per criterion, at temperature 0 with a pinned
  prompt version and a recorded seed (FR-E-09);
- the model returns a verdict and quotes, never a number;
- every quote is re-located in the stored transcript *in code*; an
  unverified quote cannot support anything but `not_assessed`;
- the numeric score and the weighted total are computed, not generated;
- each criterion is persisted in its own transaction (score + evidence), so
  a crash or a human-review pause resumes at the next criterion and never
  writes a score twice (deviation #9).

The grader's input is text only: rubric, candidate/interviewer turns,
trusted reference chunks, CV chunks labelled as candidate claims. No audio
features, no name, no other candidates (NFR-13, FAIR-11, FAIR-16).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import delete, select

from app.adapters.gateway.limiter import Priority
from app.db.models import (
    Application,
    CriterionScore,
    Evidence,
    GradingRun,
    InterviewSession,
    InterviewTurn,
    Rubric,
    RubricCriterion,
    RunHighlight,
)
from app.domain.enums import (
    CriterionKind,
    CriterionVerdict,
    DocumentKind,
    EvidenceSource,
    GradingStatus,
    HighlightKind,
    TurnSpeaker,
    VerificationStatus,
)
from app.domain.rubric.evidence import locate, span_ms
from app.domain.rubric.scoring import ScoredCriterion, overall_score, recommend, score_for
from app.graphs.grading.state import GradingContext, GradingState
from app.services import prompts
from app.services.retrieval import hybrid_search

log = logging.getLogger("app.grading")

Update = dict[str, Any]


class TranscriptChanged(Exception):
    """The transcript differs from the one the run was created for (EC-D-05)."""


class GradingFailed(Exception):
    """A run that cannot produce evidence fails loudly (FR-E-05)."""


def transcript_checksum(turns: list[InterviewTurn]) -> str:
    import hashlib

    payload = "\n".join(
        f"{t.turn_index}|{t.speaker.value}|{t.text or ''}"
        for t in turns
        if t.speaker is not TurnSpeaker.system
    )
    return hashlib.sha256(payload.encode()).hexdigest()


# ------------------------------------------------------------------ nodes


async def load_transcript(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    async with runtime.context.sessionmaker() as db:
        run = await db.get(GradingRun, uuid.UUID(state["run_id"]))
        assert run is not None
        session = await db.get(InterviewSession, run.session_id)
        assert session is not None
        application = await db.get(Application, session.application_id)
        assert application is not None
        rubric = await db.get(Rubric, run.rubric_id)
        assert rubric is not None
        turns = list(
            (
                await db.execute(
                    select(InterviewTurn)
                    .where(InterviewTurn.session_id == session.id)
                    .order_by(InterviewTurn.turn_index)
                )
            ).scalars()
        )
        if transcript_checksum(turns) != run.transcript_checksum:
            raise TranscriptChanged(
                "the transcript changed after this run was created; start a new run"
            )
        criteria = (
            await db.execute(
                select(RubricCriterion)
                .where(RubricCriterion.rubric_id == rubric.id)
                .order_by(RubricCriterion.order_index)
            )
        ).scalars()
        return {
            "session_id": str(session.id),
            "rubric_id": str(rubric.id),
            "application_id": str(application.id),
            "job_id": str(application.job_id),
            "resume_document_id": str(application.resume_document_id)
            if application.resume_document_id
            else None,
            "prompt_version": run.prompt_version or prompts.GRADING_PROMPT_VERSION,
            "transcript_checksum": run.transcript_checksum or "",
            "scoring_notes": rubric.scoring_notes,
            "pass_threshold": float(
                rubric.pass_threshold or runtime.context.settings.default_pass_threshold
            ),
            "transcript": [
                {
                    "turn_id": str(t.id),
                    "turn_index": t.turn_index,
                    "speaker": t.speaker.value,
                    # A truncated interviewer turn is quoted as heard (schema.dbml truncated_at_ms).
                    "text": t.text or "",
                    "started_ms": t.started_ms,
                    "ended_ms": t.ended_ms if t.ended_ms is not None else t.started_ms,
                    "words": t.words,
                    "criterion_id": str(t.criterion_id) if t.criterion_id else None,
                }
                for t in turns
                if t.speaker is not TurnSpeaker.system and t.text
            ],
            "criteria": [
                {
                    "id": str(c.id),
                    "code": c.code,
                    "title": c.title,
                    "description": c.description,
                    "kind": c.kind.value,
                    "weight": str(c.weight),
                    "max_score": c.max_score,
                    "probe_hint": c.probe_hint,
                }
                for c in criteria
            ],
            "usage": {"prompt": 0, "completion": 0},
        }


async def plan(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    async with runtime.context.sessionmaker() as db:
        done = set(
            (
                await db.execute(
                    select(CriterionScore.criterion_id).where(
                        CriterionScore.grading_run_id == uuid.UUID(state["run_id"])
                    )
                )
            ).scalars()
        )
    queue = [c["id"] for c in state["criteria"] if uuid.UUID(c["id"]) not in done]
    return {"queue": queue, "scored": state.get("scored") or []}


def _criterion(state: GradingState) -> dict[str, Any]:
    wanted = state["queue"][0]
    return next(c for c in state["criteria"] if c["id"] == wanted)


async def select_evidence(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    criterion = _criterion(state)
    turns = state["transcript"]
    # Turns that probed this criterion (and their answers) first, then the
    # rest, bounded so the prompt fits. Interviewer turns stay for context;
    # only candidate turns can be quoted.
    probed = {t["turn_index"] for t in turns if t["criterion_id"] == criterion["id"]}
    related = probed | {i + 1 for i in probed}
    ordered = sorted(turns, key=lambda t: (t["turn_index"] not in related, t["turn_index"]))
    selected: list[dict[str, Any]] = []
    budget = 14_000
    for turn in ordered:
        if budget - len(turn["text"]) < 0:
            break
        budget -= len(turn["text"])
        selected.append(
            {"turn_index": turn["turn_index"], "speaker": turn["speaker"], "text": turn["text"]}
        )
    selected.sort(key=lambda t: t["turn_index"])
    return {"current": {"criterion_id": criterion["id"], "transcript": selected}}


async def ground(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    criterion = _criterion(state)
    current = dict(state["current"] or {})
    answers = " ".join(t["text"] for t in current["transcript"] if t["speaker"] == "candidate")[
        :600
    ]
    query = f"{criterion['title']}. {criterion.get('description') or ''} {answers}".strip()
    ctx = runtime.context
    async with ctx.sessionmaker() as db:
        # FR-B-12 / SEC-16: grading-time retrieval reads trusted documents only.
        references = await hybrid_search(
            db,
            ctx.providers,
            ctx.settings,
            query=query,
            priority=Priority.WORKER,
            job_id=uuid.UUID(state["job_id"]),
            kinds=[DocumentKind.job_spec, DocumentKind.reference, DocumentKind.rubric_source],
            trusted_only=True,
            keep=3,
        )
        resume = []
        if state.get("resume_document_id"):
            resume = await hybrid_search(
                db,
                ctx.providers,
                ctx.settings,
                query=f"{criterion['title']} {criterion.get('probe_hint') or ''}",
                priority=Priority.WORKER,
                document_ids=[uuid.UUID(state["resume_document_id"])],
                rerank=False,
                keep=2,
            )
    current["references"] = [
        {"id": str(r.chunk_id), "section": r.section_path, "text": r.content[:1200]}
        for r in references
    ]
    current["resume"] = [
        {"id": str(r.chunk_id), "text": r.content[:800], "label": "candidate claim"} for r in resume
    ]
    return {"current": current}


async def score_criterion(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    criterion = _criterion(state)
    current = dict(state["current"] or {})
    settings = runtime.context.settings
    messages = prompts.score_criterion(
        criterion=criterion,
        scoring_notes=state.get("scoring_notes"),
        transcript=current["transcript"],
        references=current.get("references") or [],
        resume=current.get("resume") or [],
    )
    usage = dict(state.get("usage") or {"prompt": 0, "completion": 0})
    raw: dict[str, Any] | None = None
    model = state.get("llm_model")
    for _ in range(2):  # one re-ask on schema-invalid output (EC-S-05)
        result = await runtime.context.providers.llm.complete(
            messages,
            priority=Priority.WORKER,
            json_schema=prompts.SCORE_SCHEMA,
            temperature=float(settings.grading_temperature),
            seed=settings.grading_seed,
            reasoning_effort=settings.grading_reasoning_effort,
            max_tokens=settings.grading_max_tokens,
        )
        usage["prompt"] += result.prompt_tokens
        usage["completion"] += result.completion_tokens
        model = result.model  # the model that answered, not the alias (FAIR-15)
        try:
            raw = json.loads(result.text[result.text.find("{") : result.text.rfind("}") + 1])
            if raw.get("verdict") in {v.value for v in CriterionVerdict}:
                break
        except json.JSONDecodeError:
            pass
        raw = None
    if raw is None:
        raise GradingFailed(f"the grader returned no valid verdict for {criterion['code']}")
    current["result"] = raw
    return {"current": current, "usage": usage, "llm_model": model}


async def verify_quotes(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    criterion = _criterion(state)
    current = dict(state["current"] or {})
    result = current["result"]
    threshold = runtime.context.settings.fuzzy_quote_threshold
    candidate_turns = [t for t in state["transcript"] if t["speaker"] == "candidate"]
    by_index = {t["turn_index"]: t for t in candidate_turns}
    evidence: list[dict[str, Any]] = []

    for item in (result.get("quotes") or [])[:4]:
        quote = str(item.get("quote") or "")[:600]
        cited = by_index.get(item.get("turn_index"))
        # The cited turn first; if the model cited the wrong turn, any
        # candidate turn. Never an interviewer turn: that is not evidence.
        for turn in [cited, *candidate_turns] if cited else candidate_turns:
            if turn is None:
                continue
            match = locate(quote, turn["text"], fuzzy_threshold=threshold)
            if match.status != "unverified":
                start, end = span_ms(
                    quote,
                    turn.get("words"),
                    fallback=(turn["started_ms"], turn["ended_ms"]),
                    fuzzy_threshold=threshold,
                )
                evidence.append(
                    {
                        "source": "transcript",
                        "quote": quote,
                        "turn_id": turn["turn_id"],
                        "start_ms": start,
                        "end_ms": end,
                        "match_offset": match.offset,
                        "match_score": match.score,
                        "verification": match.status,
                    }
                )
                break
        else:
            target = cited or (candidate_turns[0] if candidate_turns else None)
            if target is not None:
                evidence.append(
                    {
                        "source": "transcript",
                        "quote": quote,
                        "turn_id": target["turn_id"],
                        "start_ms": target["started_ms"],
                        "end_ms": target["ended_ms"],
                        "match_offset": None,
                        "match_score": None,
                        "verification": "unverified",
                    }
                )
    resume_chunks = {c["id"]: c for c in current.get("resume") or []}
    for item in (result.get("resume_quotes") or [])[:2]:
        chunk = resume_chunks.get(str(item.get("chunk_id")))
        if chunk is None:
            continue
        quote = str(item.get("quote") or "")[:600]
        match = locate(quote, chunk["text"], fuzzy_threshold=threshold)
        evidence.append(
            {
                "source": "resume",
                "quote": quote,
                "document_chunk_id": chunk["id"],
                "match_offset": match.offset,
                "match_score": match.score,
                "verification": match.status,
            }
        )
    references = {r["id"]: r for r in current.get("references") or []}
    for reference_id in (result.get("reference_ids") or [])[:3]:
        reference = references.get(str(reference_id))
        if reference is not None:
            snippet = reference["text"][:240]
            evidence.append(
                {
                    "source": "reference_doc",
                    "quote": snippet,
                    "document_chunk_id": reference["id"],
                    "match_offset": 0,
                    "match_score": 1.0,
                    "verification": "verified_exact",
                }
            )

    verdict = CriterionVerdict(result["verdict"])
    confidence = float(result.get("confidence") or 0)
    rationale = str(result.get("rationale") or "")[:2000]
    supported = any(
        e["source"] in ("transcript", "resume") and e["verification"] != "unverified"
        for e in evidence
    )
    any_unverified = any(e["verification"] == "unverified" for e in evidence)
    if verdict is not CriterionVerdict.not_assessed and not supported:
        # FR-E-06: no verified quote -> it cannot stand as a scored verdict.
        verdict = CriterionVerdict.not_assessed
        rationale = (
            rationale + " [No quote could be verified against the transcript; held for review.]"
        ).strip()
        any_unverified = True
    needs_review = (
        any_unverified
        or confidence < runtime.context.settings.low_confidence_threshold
        or (
            criterion["kind"] == CriterionKind.red_flag.value and verdict is CriterionVerdict.met
        )  # FAIR-07
    )
    current["verified"] = {
        "verdict": verdict.value,
        "confidence": round(min(1.0, max(0.0, confidence)), 4),
        "rationale": rationale,
        "needs_review": needs_review,
        "evidence": evidence,
    }
    return {"current": current}


async def persist_criterion(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    criterion = _criterion(state)
    verified = (state["current"] or {})["verified"]
    verdict = CriterionVerdict(verified["verdict"])
    run_id = uuid.UUID(state["run_id"])
    criterion_id = uuid.UUID(criterion["id"])
    async with runtime.context.sessionmaker() as db:
        # Upsert by delete + insert inside one transaction: the evidence goes
        # with the score (cascade), and uq_score_per_criterion makes a racing
        # duplicate fail instead of producing two rows.
        await db.execute(
            delete(CriterionScore).where(
                CriterionScore.grading_run_id == run_id, CriterionScore.criterion_id == criterion_id
            )
        )
        score = CriterionScore(
            grading_run_id=run_id,
            criterion_id=criterion_id,
            score=score_for(verdict, criterion["max_score"]),
            max_score=criterion["max_score"],
            verdict=verdict,
            confidence=Decimal(str(verified["confidence"])),
            needs_review=verified["needs_review"],
            rationale=verified["rationale"],
        )
        db.add(score)
        await db.flush()
        for item in verified["evidence"]:
            db.add(
                Evidence(
                    criterion_score_id=score.id,
                    source=EvidenceSource(item["source"]),
                    quote=item["quote"],
                    turn_id=uuid.UUID(item["turn_id"]) if item.get("turn_id") else None,
                    start_ms=item.get("start_ms"),
                    end_ms=item.get("end_ms"),
                    document_chunk_id=uuid.UUID(item["document_chunk_id"])
                    if item.get("document_chunk_id")
                    else None,
                    match_offset=item.get("match_offset"),
                    match_score=Decimal(str(item["match_score"]))
                    if item.get("match_score") is not None
                    else None,
                    verification=VerificationStatus(item["verification"]),
                )
            )
        await db.commit()  # the deferred trigger checks "score has verified evidence" here
        score_id = score.id
    scored = [
        *(state.get("scored") or []),
        {
            "criterion_id": criterion["id"],
            "score_id": str(score_id),
            "title": criterion["title"],
            "kind": criterion["kind"],
            "weight": criterion["weight"],
            "max_score": criterion["max_score"],
            "verdict": verdict.value,
            "needs_review": verified["needs_review"],
            "rationale": verified["rationale"],
        },
    ]
    return {"scored": scored, "queue": state["queue"][1:], "current": None}


async def aggregate(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    settings = runtime.context.settings
    run_id = uuid.UUID(state["run_id"])
    async with runtime.context.sessionmaker() as db:
        scores = list(
            (
                await db.execute(
                    select(CriterionScore).where(CriterionScore.grading_run_id == run_id)
                )
            ).scalars()
        )
        kinds = {c["id"]: c for c in state["criteria"]}
        items = [
            ScoredCriterion(
                kind=CriterionKind(kinds[str(s.criterion_id)]["kind"]),
                weight=Decimal(kinds[str(s.criterion_id)]["weight"]),
                max_score=s.max_score,
                verdict=s.verdict,
            )
            for s in scores
        ]
        overall = overall_score(items)
        recommendation, borderline = recommend(
            overall,
            pass_threshold=Decimal(str(state["pass_threshold"])),
            margin=settings.borderline_margin,
        )
        needs_review = borderline or any(s.needs_review for s in scores)

        # Highlights are built from scores, never generated: every bullet is
        # a criterion with evidence under it (FR-E-05, FAIR-02).
        await db.execute(delete(RunHighlight).where(RunHighlight.grading_run_id == run_id))
        strengths = [
            s
            for s in scores
            if s.verdict is CriterionVerdict.met
            and kinds[str(s.criterion_id)]["kind"] != "red_flag"
        ]
        gaps = [
            s
            for s in scores
            if s.verdict in (CriterionVerdict.not_met, CriterionVerdict.partially_met)
        ]
        gaps += [
            s
            for s in scores
            if s.verdict is CriterionVerdict.met
            and kinds[str(s.criterion_id)]["kind"] == "red_flag"
        ]
        for kind, rows in ((HighlightKind.strength, strengths), (HighlightKind.gap, gaps)):
            for order, score in enumerate(rows):
                title = kinds[str(score.criterion_id)]["title"]
                db.add(
                    RunHighlight(
                        grading_run_id=run_id,
                        criterion_score_id=score.id,
                        kind=kind,
                        text=f"{title}: {(score.rationale or '')[:300]}",
                        order_index=order,
                    )
                )
        counts = {v: sum(1 for s in scores if s.verdict is v) for v in CriterionVerdict}
        summary = (
            f"{counts[CriterionVerdict.met]} met, {counts[CriterionVerdict.partially_met]} partially met, "
            f"{counts[CriterionVerdict.not_met]} not met, {counts[CriterionVerdict.not_assessed]} not assessed."
            + (" Held for human review." if needs_review else "")
        )
        run = await db.get(GradingRun, run_id, with_for_update=True)
        assert run is not None
        usage = state.get("usage") or {}
        run.overall_score = overall
        run.recommendation = recommendation
        run.summary = summary
        run.llm_model = state.get("llm_model")
        run.llm_prompt_tokens = int(usage.get("prompt", 0))
        run.llm_completion_tokens = int(usage.get("completion", 0))
        run.status = GradingStatus.awaiting_review if needs_review else GradingStatus.running
        await db.commit()
    return {
        "overall": float(overall) if overall is not None else None,
        "recommendation": recommendation.value,
        "needs_review": needs_review,
    }


async def human_review(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    """FR-E-08 / FR-F-03: the run stops here until a person decides. The
    pause lives in the checkpoint, so it survives any restart."""
    decision = interrupt({"run_id": state["run_id"], "reason": "needs_review"})
    return {"decision": decision}


async def apply_decision(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    # The decision row and the stage change were written by the API in one
    # transaction (FR-F-01); the graph only records that the gate was passed.
    log.info(
        "review decision applied",
        extra={
            "run_id": state["run_id"],
            "decision": (state.get("decision") or {}).get("decision_id"),
        },
    )
    return {}


async def complete(state: GradingState, runtime: Runtime[GradingContext]) -> Update:
    async with runtime.context.sessionmaker() as db:
        run = await db.get(GradingRun, uuid.UUID(state["run_id"]), with_for_update=True)
        assert run is not None
        run.status = GradingStatus.succeeded
        run.finished_at = datetime.now(UTC)
        run.error = None
        await db.commit()
    return {}
