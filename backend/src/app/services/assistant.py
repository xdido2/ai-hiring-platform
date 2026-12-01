"""Recruiter assistant: cross-candidate questions, grounded and cited (FR-G-05..07).

Scope first (FR-G-07): every source is drawn from applications to jobs the
asking principal may see, narrowed to the conversation's job when it has
one. Four kinds of source, each with an id the model must cite:

- `job_overview` (system data): per job, applications by stage and the top
  interview scores, so "how many candidates?" and "who scored best?" have a
  source;
- `candidate_record` (system data): the scorecard of a candidate the question
  names, found by `domain/text/names.py` across scripts and case endings
  ("Абдурашида" -> "Abdurashid Demo"), plus their own answers and CV start;
  a question about "the candidate" with at most MAX_NAMED in scope gets all;
- `interview_answer`: candidate turns found by full-text search;
- `cv_excerpt`: CV chunks by hybrid search, labelled as candidate claims.

Searched sources are reranked and cut; the overview and the named
candidate's material are pinned, because "Абдурашид" alone shares no words
with anything and a reranker would drop it.

The model always answers (a greeting used to get "no source" without any
model call) and picks a mode. The service, not the model, decides what is
shown (`grounding`):
- `cited`: mode `answer` with at least one citation it was actually given;
  invented ids are dropped;
- `conversational`: mode `chat`, accepted only if the text names no
  candidate in scope, so a claim cannot slip out uncited;
- `no_source`: everything else, with a fixed text in the reply language.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import (
    Application,
    AssistantConversation,
    AssistantMessage,
    DocumentChunk,
    InterviewSession,
    InterviewTurn,
    Job,
    User,
)
from app.domain.enums import AssistantGrounding, MessageModality, MessageRole, TurnSpeaker
from app.domain.text.language import reply_language
from app.domain.text.names import mentioned_names, mentions_any
from app.domain.text.normalize import tokens
from app.errors import NotFound
from app.security.rbac import StaffPrincipal
from app.services import prompts
from app.services.applications import pipeline, stage_counts
from app.services.jobs import get_visible_job, visible_jobs
from app.services.retrieval import ASSISTANT_INSTRUCTION, _or_tsquery, hybrid_search
from app.services.scorecard import scorecard

NO_SOURCE = {
    "uz": "Sizga ochiq intervyular va rezyumelarda bu savolga javob topilmadi.",
    "ru": "В интервью и резюме, которые вам доступны, ответа на этот вопрос нет.",
    "en": "I could not find this in the interviews or CVs you have access to.",
}
DEFAULT_LANGUAGE = "uz"  # the primary demo language (ADR-0012)

MAX_NAMED = 3  # candidates pulled in by name per question
NAMED_TURNS = 4
NAMED_CV_CHUNKS = 2
MAX_JOBS_IN_OVERVIEW = 5
TOP_IN_OVERVIEW = 5
MAX_SEARCHED = 8  # reranked sources kept after the cut-off
CHAT_MAX_CHARS = 600
# Words that point back at someone already named: "а его оценки?", "uning bahosi?".
_REFERS_BACK = frozenset({
    "он", "его", "ему", "него", "нему", "ним", "нём", "она", "её", "ее", "ей", "неё", "нее",
    "ней", "они", "их", "им", "них", "u", "uning", "unga", "uni", "undan", "he", "him",
    "his", "she", "her", "they", "them", "their"
})  # fmt: skip
# "How is our candidate doing?" names nobody, but with a handful of candidates
# in scope it is not ambiguous either.
_CANDIDATE_WORDS = ("кандидат", "candidate", "nomzod")


async def create_conversation(
    db: AsyncSession, principal: StaffPrincipal, job_id: uuid.UUID | None, title: str | None
) -> AssistantConversation:
    if job_id is not None:
        await get_visible_job(db, principal, job_id)
    conversation = AssistantConversation(
        recruiter_user_id=principal.user_id, job_id=job_id, title=title
    )
    db.add(conversation)
    await db.commit()
    return conversation


async def list_conversations(
    db: AsyncSession, principal: StaffPrincipal, job_id: uuid.UUID | None
) -> list[AssistantConversation]:
    """The caller's own conversations, newest first. Never anyone else's (FR-G-07)."""
    query = select(AssistantConversation).where(
        AssistantConversation.recruiter_user_id == principal.user_id
    )
    if job_id is not None:
        query = query.where(AssistantConversation.job_id == job_id)
    result = await db.execute(query.order_by(AssistantConversation.created_at.desc()).limit(100))
    return list(result.scalars())


async def get_conversation(
    db: AsyncSession, principal: StaffPrincipal, conversation_id: uuid.UUID
) -> AssistantConversation:
    conversation = await db.get(AssistantConversation, conversation_id)
    if conversation is None or conversation.recruiter_user_id != principal.user_id:
        raise NotFound("conversation not found")
    return conversation


async def messages(db: AsyncSession, conversation_id: uuid.UUID) -> list[AssistantMessage]:
    # A question and its reply are inserted in one transaction, so they share
    # `created_at` (now() is the transaction time); the role breaks the tie
    # (enum order: user before assistant).
    result = await db.execute(
        select(AssistantMessage)
        .where(AssistantMessage.conversation_id == conversation_id)
        .order_by(AssistantMessage.created_at, AssistantMessage.role)
    )
    return list(result.scalars())


# ------------------------------------------------------------------ sources


def _fmt_score(value: Any) -> str:
    return "—" if value is None else f"{float(value):.1f}"


def _record_text(card: dict[str, Any], job_title: str) -> str:
    """A scorecard as a few lines of system data the model can cite."""
    lines = [
        f"Candidate: {card['candidate_name']}",
        f"Job: {job_title}",
        f"Pipeline stage: {card['stage']}",
    ]
    if card.get("cv_match_score") is not None:
        lines.append(f"CV match score (0-1): {float(card['cv_match_score']):.2f}")
    if card.get("cv_profile"):
        profile = json.dumps(card["cv_profile"], ensure_ascii=False, default=str)[:500]
        lines.append(f"CV profile (candidate claims): {profile}")
    session = card.get("session")
    if session is None:
        lines.append("Interview: not taken yet")
    else:
        lines.append(
            f"Interview: {session['status']}"
            + (f" ({session['end_reason']})" if session.get("end_reason") else "")
            + f", mode {session['effective_mode'] or session['mode']}, {session['turn_count']} turns"
        )
    run = card.get("run")
    if run is None:
        lines.append("Grading: none yet")
    else:
        lines.append(
            f"Grading: {run['status']}, overall score {_fmt_score(run['overall_score'])}/100, "
            f"recommendation {run['recommendation'] or '—'}"
            + (" (scorecard is for an older transcript)" if card.get("stale") else "")
        )
        if run.get("summary"):
            lines.append(f"Grading summary: {str(run['summary'])[:400]}")
        for row in run["criteria"]:
            override = row.get("override")
            lines.append(
                f"- {row['title']}: AI verdict {row['ai_verdict']}, score "
                f"{_fmt_score(row['score'])}/{row['max_score']}"
                + (f"; reviewer changed it to {override['verdict']}" if override else "")
                + ("; needs review" if row.get("needs_review") else "")
            )
    for decision in card.get("decisions") or []:
        lines.append(
            f"Decision: {decision['decision']} -> {decision['new_stage']}"
            + (f" ({decision['reason']})" if decision.get("reason") else "")
        )
    return "\n".join(lines)[:2500]


async def _overview(
    db: AsyncSession, principal: StaffPrincipal, jobs: list[Job]
) -> list[dict[str, Any]]:
    sources = []
    for job in jobs:
        counts = await stage_counts(db, principal, job.id)
        total = sum(counts.values())
        if total == 0:
            continue
        top, _ = await pipeline(
            db, principal, job.id, stage=None, sort="score", cursor=None, limit=TOP_IN_OVERVIEW
        )
        scored = [row for row in top if row.overall_score is not None]
        stages = ", ".join(f"{stage.value} {count}" for stage, count in sorted(counts.items()))
        text = f"Job: {job.title} (status {job.status.value}). Applications: {total} ({stages})."
        if scored:
            text += " Top interview scores: " + "; ".join(
                f"{row.candidate_name} {_fmt_score(row.overall_score)}/100"
                f" ({row.recommendation or '—'})"
                for row in scored
            )
        else:
            text += " No interview has been scored yet."
        sources.append(
            {
                "id": f"job:{job.id}",
                "kind": "job_overview",
                "text": text,
                "job_id": str(job.id),
                "job_title": job.title,
                "pinned": True,
            }
        )
    return sources


async def _named(
    db: AsyncSession,
    principal: StaffPrincipal,
    application_id: uuid.UUID,
    job_title: str,
    question: str,
) -> list[dict[str, Any]]:
    """Everything about one candidate the question names: record, answers, CV start."""
    card = await scorecard(db, principal, application_id)
    name = card["candidate_name"]
    found: list[dict[str, Any]] = [
        {
            "id": f"application:{application_id}",
            "kind": "candidate_record",
            "candidate": name,
            "text": _record_text(card, job_title),
            "application_id": str(application_id),
            "pinned": True,
        }
    ]
    session = card.get("session")
    if session is not None:
        turns = list(
            (
                await db.execute(
                    select(InterviewTurn)
                    .where(
                        InterviewTurn.session_id == session["id"],
                        InterviewTurn.speaker == TurnSpeaker.candidate,
                    )
                    .order_by(InterviewTurn.turn_index)
                )
            ).scalars()
        )
        asked = set(tokens(question))
        # Answers that share words with the question first, then the earliest.
        turns.sort(key=lambda t: (-len(asked & set(tokens(t.text or ""))), t.turn_index))
        for turn in turns[:NAMED_TURNS]:
            found.append(
                {
                    "id": f"turn:{turn.id}",
                    "kind": "interview_answer",
                    "candidate": name,
                    "text": (turn.text or "")[:700],
                    "application_id": str(application_id),
                    "session_id": str(session["id"]),
                    "start_ms": turn.started_ms,
                    "pinned": True,
                }
            )
    application = await db.get(Application, application_id)
    if application is not None and application.resume_document_id is not None:
        chunks = (
            await db.execute(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == application.resume_document_id)
                .order_by(DocumentChunk.chunk_index)
                .limit(NAMED_CV_CHUNKS)
            )
        ).scalars()
        for chunk in chunks:
            found.append(
                {
                    "id": f"chunk:{chunk.id}",
                    "kind": "cv_excerpt",
                    "candidate": name,
                    "text": chunk.content[:700],
                    "application_id": str(application_id),
                    "page": chunk.page_from,
                    "pinned": True,
                }
            )
    return found


async def _searched(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    job_ids: Any,
    question: str,
) -> list[dict[str, Any]]:
    """Full-text over candidate answers plus hybrid over CVs, reranked and cut."""
    sources: list[dict[str, Any]] = []
    tsquery = _or_tsquery(question)
    if tsquery:
        ts = func.to_tsquery(literal_column("'simple'"), tsquery)
        vector = func.to_tsvector(literal_column("'simple'"), func.coalesce(InterviewTurn.text, ""))
        rows = (
            await db.execute(
                select(InterviewTurn, InterviewSession.id, Application.id, User.full_name)
                .join(InterviewSession, InterviewSession.id == InterviewTurn.session_id)
                .join(Application, Application.id == InterviewSession.application_id)
                .join(User, User.id == Application.candidate_user_id)
                .where(
                    Application.job_id.in_(job_ids),
                    InterviewTurn.speaker == TurnSpeaker.candidate,
                    vector.op("@@")(ts),
                )
                .order_by(func.ts_rank(vector, ts).desc())
                .limit(20)
            )
        ).all()
        for turn, session_id, application_id, name in rows:
            sources.append(
                {
                    "id": f"turn:{turn.id}",
                    "kind": "interview_answer",
                    "candidate": name,
                    "text": (turn.text or "")[:700],
                    "application_id": str(application_id),
                    "session_id": str(session_id),
                    "start_ms": turn.started_ms,
                }
            )
    resumes = (
        await db.execute(
            select(Application.resume_document_id, Application.id, User.full_name)
            .join(User, User.id == Application.candidate_user_id)
            .where(Application.job_id.in_(job_ids), Application.resume_document_id.is_not(None))
        )
    ).all()
    if resumes:
        owner = {doc: (app_id, name) for doc, app_id, name in resumes if doc is not None}
        hits = await hybrid_search(
            db,
            providers,
            settings,
            query=question,
            priority=Priority.ASSISTANT,
            document_ids=list(owner),
            rerank=False,
            keep=10,
        )
        for hit in hits:
            application_id, name = owner[hit.document_id]
            sources.append(
                {
                    "id": f"chunk:{hit.chunk_id}",
                    "kind": "cv_excerpt",
                    "candidate": name,
                    "text": hit.content[:700],
                    "application_id": str(application_id),
                    "page": hit.page_from,
                }
            )
    if not sources:
        return []
    ranked = await providers.reranker.rerank(
        question,
        [s["text"] for s in sources],
        instruction=ASSISTANT_INSTRUCTION,
        priority=Priority.ASSISTANT,
    )
    return [sources[h.index] for h in ranked if h.score >= settings.rerank_cutoff][:MAX_SEARCHED]


async def _sources(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    principal: StaffPrincipal,
    job_id: uuid.UUID | None,
    question: str,
    previous_question: str | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """The sources for one question, plus every candidate name in scope (for the chat guard)."""
    job_query = visible_jobs(principal)
    if job_id is not None:
        job_query = job_query.where(Job.id == job_id)
    jobs = list((await db.execute(job_query.order_by(Job.created_at.desc()))).scalars())
    job_ids = [job.id for job in jobs]
    if not job_ids:
        return [], []
    titles = {job.id: job.title for job in jobs}
    roster = (
        await db.execute(
            select(Application.id, Application.job_id, User.full_name)
            .join(User, User.id == Application.candidate_user_id)
            .where(Application.job_id.in_(job_ids))
        )
    ).all()
    names = {str(app_id): name for app_id, _, name in roster}
    job_of = {str(app_id): job for app_id, job, _ in roster}
    named = mentioned_names(question, names, limit=MAX_NAMED)
    if not named and previous_question and _REFERS_BACK & set(tokens(question)):
        # "а его оценки?" names nobody; it is about whoever the last question named.
        named = mentioned_names(previous_question, names, limit=MAX_NAMED)
    if (
        not named
        and len(names) <= MAX_NAMED
        and any(t.startswith(_CANDIDATE_WORDS) for t in tokens(question))
    ):
        # "Ну как там наш кандидат?": nobody named, but only a few in scope,
        # so every one of them is who the question is about.
        named = list(names)

    sources: list[dict[str, Any]] = []
    with_applications = {job for _, job, _ in roster}
    overview_jobs = [job for job in jobs if job.id in with_applications][:MAX_JOBS_IN_OVERVIEW]
    sources += await _overview(db, principal, overview_jobs)
    for key in named:
        sources += await _named(db, principal, uuid.UUID(key), titles[job_of[key]], question)
    seen = {s["id"] for s in sources}
    for source in await _searched(db, providers, settings, job_ids, question):
        if source["id"] not in seen:
            seen.add(source["id"])
            sources.append(source)
    return sources, sorted(set(names.values()))


# ------------------------------------------------------------------ ask

_CITATION_FIELDS = (
    "id",
    "kind",
    "candidate",
    "application_id",
    "session_id",
    "start_ms",
    "page",
    "job_id",
    "job_title",
)
_PROMPT_FIELDS = ("id", "kind", "candidate", "text")


def _parse(text: str) -> dict[str, Any]:
    try:
        raw = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except json.JSONDecodeError:
        return {}
    return raw if isinstance(raw, dict) else {}


async def ask(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    principal: StaffPrincipal,
    conversation_id: uuid.UUID,
    question: str,
    *,
    locale: str | None = None,
    modality: MessageModality = MessageModality.text,
    audio_key: str | None = None,
) -> AssistantMessage:
    started = time.perf_counter()
    conversation = await get_conversation(db, principal, conversation_id)
    earlier = await messages(db, conversation.id)
    history = [{"role": m.role.value, "text": m.content[:1000]} for m in earlier]
    previous_question = next(
        (m.content for m in reversed(earlier) if m.role == MessageRole.user), None
    )
    language = reply_language(question, fallback=locale or DEFAULT_LANGUAGE)
    db.add(
        AssistantMessage(
            conversation_id=conversation.id,
            role=MessageRole.user,
            content=question,
            modality=modality,
        )
    )
    if conversation.title is None:
        conversation.title = question[:80]
    sources, names = await _sources(
        db, providers, settings, principal, conversation.job_id, question, previous_question
    )
    result = await providers.llm.complete(
        prompts.assistant_answer(
            question=question,
            language=language,
            sources=[{k: s[k] for k in _PROMPT_FIELDS if k in s} for s in sources],
            history=history,
        ),
        priority=Priority.ASSISTANT,
        json_schema=prompts.ASSISTANT_SCHEMA,
        temperature=0,
        max_tokens=1200,
    )
    raw = _parse(result.text)
    mode, text = raw.get("mode"), str(raw.get("answer") or "").strip()
    by_id = {s["id"]: s for s in sources}
    cited_ids = list(dict.fromkeys(c for c in raw.get("citations") or [] if c in by_id))
    answer, citations = NO_SOURCE.get(language, NO_SOURCE["en"]), []
    grounding = AssistantGrounding.no_source
    if mode == "answer" and cited_ids and text:
        answer, grounding = text[:4000], AssistantGrounding.cited
        citations = [
            {k: by_id[c].get(k) for k in _CITATION_FIELDS} for c in cited_ids
        ]  # invented ids were dropped above
    elif mode == "chat" and text and not mentions_any(text, names):
        answer, grounding = text[:CHAT_MAX_CHARS], AssistantGrounding.conversational
    reply = AssistantMessage(
        conversation_id=conversation.id,
        role=MessageRole.assistant,
        content=answer,
        citations=citations,
        grounding=grounding,
        modality=modality,
        audio_object_key=audio_key,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    db.add(reply)
    await db.commit()
    return reply
