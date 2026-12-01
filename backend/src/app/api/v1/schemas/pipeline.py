"""Recruiter schemas: documents, applications, invites, sessions, scorecards, decisions, assistant."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import Field

from app.api.v1.schemas.common import In, Out
from app.domain.enums import (
    ApplicationSource,
    ApplicationStage,
    AssistantGrounding,
    CriterionKind,
    CriterionVerdict,
    DocumentKind,
    DocumentStatus,
    EvidenceSource,
    GradingRecommendation,
    GradingStatus,
    HighlightKind,
    InterviewLanguage,
    InterviewMode,
    InterviewPhase,
    MessageModality,
    MessageRole,
    RecordingStatus,
    ReviewDecision,
    RubricStatus,
    SessionEndReason,
    SessionStatus,
    TrustLevel,
    TurnSpeaker,
    VerificationStatus,
)


class DocumentOut(Out):
    id: uuid.UUID
    kind: DocumentKind
    job_id: uuid.UUID | None
    filename: str
    mime_type: str
    size_bytes: int
    trust_level: TrustLevel
    status: DocumentStatus
    detected_language: str | None
    page_count: int | None
    sanitation_report: str | None
    error: str | None
    created_at: datetime
    indexed_at: datetime | None


class UploadOut(Out):
    document: DocumentOut
    duplicate: bool


class SearchIn(In):
    query: str = Field(min_length=2, max_length=500)
    rerank: bool | None = None
    trusted_only: bool = True


class SearchHitOut(Out):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    section_path: str | None
    page_from: int | None
    kind: DocumentKind
    trust_level: TrustLevel
    score: float
    rank: int


class ApplicationOut(Out):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate_user_id: uuid.UUID
    stage: ApplicationStage
    source: ApplicationSource
    resume_document_id: uuid.UUID | None
    cv_profile: dict[str, Any] | None
    probing_topics: list[Any] | None
    cv_match_score: Decimal | None
    created_at: datetime
    updated_at: datetime


class PipelineItemOut(Out):
    application: ApplicationOut
    candidate_name: str
    overall_score: Decimal | None
    recommendation: str | None
    rubric_id: uuid.UUID | None
    grading_status: str | None
    session_status: str | None


class PipelinePageOut(Out):
    items: list[PipelineItemOut]
    next_cursor: str | None


class StageChangeIn(In):
    stage: ApplicationStage
    reason: str | None = Field(default=None, max_length=2000)


class InviteOut(Out):
    id: uuid.UUID
    application_id: uuid.UUID
    expires_at: datetime
    consumed_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class InviteIssuedOut(Out):
    invite: InviteOut
    token: str  # shown exactly once
    link: str
    emailed_to: str | None = None  # the candidate's address when the invitation email went out


class TurnOut(Out):
    id: uuid.UUID
    turn_index: int
    speaker: TurnSpeaker
    text: str | None
    started_ms: int
    ended_ms: int | None
    truncated_at_ms: int | None
    was_interrupted: bool
    flags: dict[str, Any]
    words: list[Any] | None
    criterion_id: uuid.UUID | None
    stt_confidence: Decimal | None
    stt_model: str | None
    stt_tail_ms: int | None
    llm_ttft_ms: int | None
    tts_first_sentence_ms: int | None


class SessionOut(Out):
    id: uuid.UUID
    application_id: uuid.UUID
    rubric_id: uuid.UUID
    status: SessionStatus
    phase: InterviewPhase
    language: InterviewLanguage
    mode: InterviewMode
    effective_mode: InterviewMode
    turn_count: int
    elapsed_sec: int
    reconnect_count: int
    recording_status: RecordingStatus
    end_reason: SessionEndReason | None
    consent_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    llm_prompt_tokens: int
    llm_completion_tokens: int
    stt_billed_seconds: int
    tts_characters: int
    provider_cost_usd: Decimal


class AbortIn(In):
    reason: str = Field(min_length=3, max_length=2000)


class RecordingOut(Out):
    url: str
    expires_in: int
    duration_ms: int | None


class EvidenceOut(Out):
    id: uuid.UUID
    source: EvidenceSource
    quote: str
    verification: VerificationStatus
    turn_index: int | None
    start_ms: int | None
    end_ms: int | None
    page: int | None
    match_score: Decimal | None


class OverrideOut(Out):
    verdict: CriterionVerdict
    reason: str
    reviewer: str
    created_at: datetime


class CriterionRowOut(Out):
    score_id: uuid.UUID
    criterion_id: uuid.UUID
    code: str
    title: str
    kind: CriterionKind
    weight: Decimal
    ai_verdict: CriterionVerdict
    score: Decimal | None
    max_score: int
    confidence: Decimal | None
    needs_review: bool
    rationale: str | None
    evidence: list[EvidenceOut]
    override: OverrideOut | None


class HighlightOut(Out):
    kind: HighlightKind
    text: str
    criterion_score_id: uuid.UUID


class RunOut(Out):
    run_id: uuid.UUID
    status: GradingStatus
    attempt: int
    overall_score: Decimal | None
    recommendation: GradingRecommendation | None
    summary: str | None
    error: str | None
    llm_model: str | None
    prompt_version: str | None
    temperature: Decimal | None
    seed: int | None
    rubric_id: uuid.UUID
    transcript_checksum: str | None
    criteria: list[CriterionRowOut]
    highlights: list[HighlightOut]


class ScorecardSessionOut(Out):
    id: uuid.UUID
    status: SessionStatus
    end_reason: SessionEndReason | None
    mode: InterviewMode
    effective_mode: InterviewMode
    reconnect_count: int
    recording_status: RecordingStatus
    recording_duration_ms: int | None
    turn_count: int


class DecisionBriefOut(Out):
    decision: ReviewDecision
    new_stage: ApplicationStage
    reason: str
    created_at: datetime
    reviewer_user_id: uuid.UUID


class ScorecardOut(Out):
    application_id: uuid.UUID
    candidate_name: str
    stage: ApplicationStage
    cv_profile: dict[str, Any] | None
    probing_topics: list[Any] | None
    cv_match_score: Decimal | None
    session: ScorecardSessionOut | None
    run: RunOut | None
    stale: bool
    decisions: list[DecisionBriefOut]


class DecisionIn(In):
    decision: ReviewDecision
    reason: str = Field(min_length=3, max_length=2000)
    grading_run_id: uuid.UUID | None = None


class DecisionOut(Out):
    id: uuid.UUID
    application_id: uuid.UUID
    grading_run_id: uuid.UUID | None
    reviewer_user_id: uuid.UUID
    decision: ReviewDecision
    previous_stage: ApplicationStage
    new_stage: ApplicationStage
    reason: str
    created_at: datetime


class OverrideIn(In):
    verdict: CriterionVerdict
    reason: str = Field(min_length=3, max_length=2000)


class OverrideCreatedOut(Out):
    id: uuid.UUID
    criterion_score_id: uuid.UUID
    verdict: CriterionVerdict
    reason: str
    created_at: datetime


class DecisionRecordOut(Out):
    application_id: uuid.UUID
    rubric: dict[str, Any] | None
    transcript: list[dict[str, Any]]
    scorecard: RunOut | None
    decisions: list[dict[str, Any]]


class ConversationIn(In):
    job_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=120)


class ConversationOut(Out):
    id: uuid.UUID
    job_id: uuid.UUID | None
    title: str | None
    created_at: datetime


class AskIn(In):
    question: str = Field(min_length=1, max_length=2000)
    # The UI language: the reply follows the question's language, and this
    # when the question is too short to tell ("ok", a bare name).
    locale: InterviewLanguage | None = None


class MessageOut(Out):
    id: uuid.UUID
    role: MessageRole
    content: str
    citations: list[Any] | None
    grounding: AssistantGrounding | None  # assistant replies: cited / no_source / conversational
    modality: MessageModality
    latency_ms: int | None
    created_at: datetime


class AuditOut(Out):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    payload: dict[str, Any] | None
    created_at: datetime


class RubricBriefOut(Out):
    id: uuid.UUID
    version: int
    status: RubricStatus
