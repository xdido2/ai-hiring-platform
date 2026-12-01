"""`jobs`: the intake gate and the interview budget (FR-B-01, FR-B-06)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, SmallInteger, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk
from app.db.models.enums import InterviewLanguage, InterviewMode, JobStatus, pg_enum


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("max_turns BETWEEN 1 AND 60", name="turn_budget"),
        CheckConstraint("max_duration_sec BETWEEN 60 AND 5400", name="time_budget"),
        Index("ix_jobs_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[JobStatus] = mapped_column(
        pg_enum(JobStatus, "job_status"), server_default=text("'draft'")
    )
    interview_language: Mapped[InterviewLanguage] = mapped_column(
        pg_enum(InterviewLanguage, "interview_language")
    )
    interview_mode: Mapped[InterviewMode] = mapped_column(
        pg_enum(InterviewMode, "interview_mode"), server_default=text("'voice'")
    )
    interviewer_voice_id: Mapped[str | None] = mapped_column(Text)
    interviewer_persona: Mapped[str | None] = mapped_column(Text)
    max_turns: Mapped[int] = mapped_column(SmallInteger)
    max_duration_sec: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
