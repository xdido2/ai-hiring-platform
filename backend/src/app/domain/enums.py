"""Every enum in the schema, as plain Python (schema.dbml, 25 enums).

Lives in domain/ because the state machines and scoring rules are written in
these terms and domain/ imports nothing from the outside (code-layout.md
rule 1). db/models/enums.py binds them to native Postgres enum types.
"""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    recruiter = "recruiter"
    hiring_manager = "hiring_manager"
    candidate = "candidate"


class JobStatus(StrEnum):
    draft = "draft"
    open = "open"
    paused = "paused"
    closed = "closed"


class InterviewLanguage(StrEnum):
    en = "en"
    ru = "ru"
    uz = "uz"


class InterviewMode(StrEnum):
    voice = "voice"
    text = "text"


class RubricStatus(StrEnum):
    draft = "draft"
    active = "active"
    archived = "archived"


class CriterionKind(StrEnum):
    required_skill = "required_skill"
    must_check_topic = "must_check_topic"
    red_flag = "red_flag"


class DocumentKind(StrEnum):
    job_spec = "job_spec"
    reference = "reference"
    rubric_source = "rubric_source"
    resume = "resume"


class DocumentStatus(StrEnum):
    uploaded = "uploaded"
    parsing = "parsing"
    parsed = "parsed"
    indexing = "indexing"
    indexed = "indexed"
    failed = "failed"


class TrustLevel(StrEnum):
    trusted = "trusted"
    untrusted = "untrusted"


class ApplicationStage(StrEnum):
    applied = "applied"
    invited = "invited"
    screening_in_progress = "screening_in_progress"
    pending_review = "pending_review"
    shortlisted = "shortlisted"
    rejected = "rejected"


class ApplicationSource(StrEnum):
    self_apply = "self_apply"
    bulk_import = "bulk_import"


class SessionStatus(StrEnum):
    pending = "pending"
    active = "active"
    disconnected = "disconnected"
    completed = "completed"
    abandoned = "abandoned"
    expired = "expired"


LIVE_SESSION_STATUSES = (SessionStatus.pending, SessionStatus.active, SessionStatus.disconnected)


class InterviewPhase(StrEnum):
    intro = "intro"
    cv_probe = "cv_probe"
    rubric_topics = "rubric_topics"
    follow_up = "follow_up"
    wrap_up = "wrap_up"
    ended = "ended"


class SessionEndReason(StrEnum):
    completed = "completed"
    budget_exhausted = "budget_exhausted"
    candidate_left = "candidate_left"
    timeout = "timeout"
    error = "error"
    aborted_by_recruiter = "aborted_by_recruiter"


class RecordingStatus(StrEnum):
    pending = "pending"
    finalizing = "finalizing"
    ready = "ready"
    failed = "failed"


class TurnSpeaker(StrEnum):
    interviewer = "interviewer"
    candidate = "candidate"
    system = "system"


class GradingStatus(StrEnum):
    queued = "queued"
    running = "running"
    awaiting_review = "awaiting_review"
    succeeded = "succeeded"
    failed = "failed"


class GradingRecommendation(StrEnum):
    advance = "advance"
    reject = "reject"
    borderline = "borderline"


class CriterionVerdict(StrEnum):
    met = "met"
    partially_met = "partially_met"
    not_met = "not_met"
    not_assessed = "not_assessed"


class EvidenceSource(StrEnum):
    transcript = "transcript"
    resume = "resume"
    reference_doc = "reference_doc"


class VerificationStatus(StrEnum):
    verified_exact = "verified_exact"
    verified_fuzzy = "verified_fuzzy"
    unverified = "unverified"


class ReviewDecision(StrEnum):
    approve_ai = "approve_ai"
    override_advance = "override_advance"
    override_reject = "override_reject"
    shortlist = "shortlist"
    reject = "reject"


class HighlightKind(StrEnum):
    strength = "strength"
    gap = "gap"


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"


class MessageModality(StrEnum):
    text = "text"
    voice = "voice"


class AssistantGrounding(StrEnum):
    """What an assistant reply rests on (FR-G-05), so the UI never has to guess."""

    cited = "cited"  # every claim comes from the listed citations
    no_source = "no_source"  # the question was about candidates; nothing in scope answers it
    conversational = "conversational"  # small talk or help, no claims about anyone
