"""Recruiter-facing job and rubric schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints

from app.api.v1.schemas.common import In, Out
from app.domain.enums import (
    CriterionKind,
    InterviewLanguage,
    InterviewMode,
    JobStatus,
    RubricStatus,
)

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,62}$")]


class JobCreate(In):
    title: Text200
    description: str | None = Field(default=None, max_length=5000)
    interview_language: InterviewLanguage
    interview_mode: InterviewMode = InterviewMode.voice
    interviewer_voice_id: str | None = Field(default=None, max_length=64)
    interviewer_persona: str | None = Field(default=None, max_length=1000)
    max_turns: int = Field(ge=1, le=60)
    max_duration_sec: int = Field(ge=60, le=5400)


class JobUpdate(In):
    title: Text200 | None = None
    description: str | None = Field(default=None, max_length=5000)
    interview_language: InterviewLanguage | None = None
    interview_mode: InterviewMode | None = None
    interviewer_voice_id: str | None = Field(default=None, max_length=64)
    interviewer_persona: str | None = Field(default=None, max_length=1000)
    max_turns: int | None = Field(default=None, ge=1, le=60)
    max_duration_sec: int | None = Field(default=None, ge=60, le=5400)


class JobTransition(In):
    status: JobStatus


class JobOut(Out):
    id: uuid.UUID
    title: str
    description: str | None
    status: JobStatus
    interview_language: InterviewLanguage
    interview_mode: InterviewMode
    interviewer_voice_id: str | None
    interviewer_persona: str | None
    max_turns: int
    max_duration_sec: int
    created_by: uuid.UUID
    published_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CriterionIn(In):
    code: Code
    title: Text200
    description: str | None = Field(default=None, max_length=4000)
    kind: CriterionKind
    weight: Decimal = Field(gt=0, le=1, max_digits=5, decimal_places=4)
    max_score: int = Field(default=5, ge=1, le=10)
    probe_hint: str | None = Field(default=None, max_length=1000)
    order_index: int | None = Field(default=None, ge=0)


class RubricCreate(In):
    pass_threshold: Decimal | None = Field(default=None, ge=0, le=1, max_digits=5, decimal_places=4)
    scoring_notes: str | None = Field(default=None, max_length=4000)
    criteria: list[CriterionIn] = Field(min_length=1, max_length=30)


class RubricUpdate(In):
    pass_threshold: Decimal | None = Field(default=None, ge=0, le=1, max_digits=5, decimal_places=4)
    scoring_notes: str | None = Field(default=None, max_length=4000)
    criteria: list[CriterionIn] | None = Field(default=None, min_length=1, max_length=30)


class CriterionOut(Out):
    id: uuid.UUID
    code: str
    title: str
    description: str | None
    kind: CriterionKind
    weight: Decimal
    max_score: int
    probe_hint: str | None
    order_index: int


class RubricOut(Out):
    id: uuid.UUID
    job_id: uuid.UUID
    version: int
    status: RubricStatus
    pass_threshold: Decimal | None
    scoring_notes: str | None
    created_at: datetime
    activated_at: datetime | None
    criteria: list[CriterionOut]
