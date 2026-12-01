"""Candidate-only response schemas (FR-A-06, ADR-0001).

These classes structurally cannot carry a rubric, score, verdict, note or
another applicant's data: the fields do not exist. A test asserts the exact
field set of each one, so adding a field here is a reviewed decision.
"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.domain.enums import ApplicationStage, InterviewLanguage, InterviewMode


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class JobPublicOut(_Out):
    id: uuid.UUID
    title: str
    description: str | None
    interview_language: InterviewLanguage
    interview_mode: InterviewMode
    max_duration_min: int


class ApplicationReceiptOut(_Out):
    application_id: uuid.UUID
    job_title: str
    status: str


class InviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=20, max_length=200)


class InvitePreflightOut(_Out):
    job_title: str
    interview_language: InterviewLanguage
    interview_mode: InterviewMode
    max_duration_min: int
    consent_text: str  # in the job's language
    # The same consent in every interview language: the candidate picks the
    # language of the interview, and consents in that language.
    consent_texts: dict[InterviewLanguage, str]
    consent_version: str
    processor: str
    in_progress: bool


class SessionStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=20, max_length=200)
    consent: bool
    mode: InterviewMode = InterviewMode.voice
    # The candidate's choice; None keeps the job's default language.
    language: InterviewLanguage | None = None


class SessionStartOut(_Out):
    session_id: uuid.UUID
    session_token: str
    expires_in: int
    ws_url: str
    resumed: bool
    mode: InterviewMode


class CandidateStatusOut(_Out):
    session_id: uuid.UUID
    status: str
    mode: InterviewMode
    ended: bool


class ApplyForm(BaseModel):
    job_id: uuid.UUID
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)


# The candidate sees a neutral label, never the internal stage, and never
# a decision before a human has communicated it (Q-09: candidate feedback is
# out of scope).
STAGE_LABEL: dict[ApplicationStage, str] = {
    ApplicationStage.applied: "received",
    ApplicationStage.invited: "invited",
    ApplicationStage.screening_in_progress: "interview in progress",
    ApplicationStage.pending_review: "under review",
    ApplicationStage.shortlisted: "under review",
    ApplicationStage.rejected: "under review",
}
