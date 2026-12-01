"""`interview_sessions` + `interview_turns`: the hot path.

thread_id plus the partial unique index is the whole disconnect/resume story:
the WebSocket holds nothing, a refresh opens a new socket, resolves the same
thread_id and resumes at the same question (FR-D-06).

Conversation state lives in the LangGraph checkpoint, never duplicated here
(FR-D-07). `phase`, `turn_count` and `elapsed_sec` are projections written
after each turn so the recruiter board can read them without loading a checkpoint.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import (
    InterviewLanguage,
    InterviewMode,
    InterviewPhase,
    RecordingStatus,
    SessionEndReason,
    SessionStatus,
    TurnSpeaker,
    pg_enum,
)


class InterviewSession(Base):
    __tablename__ = "interview_sessions"
    __table_args__ = (
        # FR-C-07: no audio before consent. A row may not leave `pending`
        # while consent_at is NULL.
        CheckConstraint(
            "status = 'pending' OR consent_at IS NOT NULL", name="consent_before_capture"
        ),
        Index("ix_sessions_application", "application_id", "started_at"),
        Index("ix_sessions_reaper", "status", "last_activity_at"),
        # EC-N-03/04: a double-clicked invite fails in the database, not in a
        # check-then-insert race in Python.
        Index(
            "ux_sessions_one_live_per_application",
            "application_id",
            unique=True,
            postgresql_where=sql_text("status IN ('pending', 'active', 'disconnected')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"))
    rubric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubrics.id"))
    status: Mapped[SessionStatus] = mapped_column(
        pg_enum(SessionStatus, "session_status"), server_default=sql_text("'pending'")
    )
    consent_at: Mapped[datetime | None]
    phase: Mapped[InterviewPhase] = mapped_column(
        pg_enum(InterviewPhase, "interview_phase"), server_default=sql_text("'intro'")
    )
    thread_id: Mapped[str] = mapped_column(Text, unique=True)
    language: Mapped[InterviewLanguage] = mapped_column(
        pg_enum(InterviewLanguage, "interview_language")
    )
    mode: Mapped[InterviewMode] = mapped_column(pg_enum(InterviewMode, "interview_mode"))
    effective_mode: Mapped[InterviewMode] = mapped_column(pg_enum(InterviewMode, "interview_mode"))
    max_turns: Mapped[int] = mapped_column(SmallInteger)
    max_duration_sec: Mapped[int] = mapped_column(Integer)
    turn_count: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("0"))
    elapsed_sec: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    reconnect_count: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("0"))
    llm_prompt_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    llm_completion_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    stt_billed_seconds: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    tts_characters: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    provider_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), server_default=sql_text("0"))
    recording_object_key: Mapped[str | None] = mapped_column(Text)
    recording_status: Mapped[RecordingStatus] = mapped_column(
        pg_enum(RecordingStatus, "recording_status"), server_default=sql_text("'pending'")
    )
    recording_duration_ms: Mapped[int | None] = mapped_column(Integer)
    end_reason: Mapped[SessionEndReason | None] = mapped_column(
        pg_enum(SessionEndReason, "session_end_reason")
    )
    started_at: Mapped[datetime | None]
    last_activity_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created_at()


class InterviewTurn(Base):
    __tablename__ = "interview_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "turn_index", name="uq_turn_index"),
        Index("ix_turns_playback", "session_id", "started_ms"),
        Index("ix_turns_flags", "flags", postgresql_using="gin"),
        # The assistant searches candidate answers by keyword (FR-G-05).
        Index(
            "ix_turns_text_tsv",
            sql_text("to_tsvector('simple', coalesce(text, ''))"),
            postgresql_using="gin",
        ),
        CheckConstraint("ended_ms IS NULL OR ended_ms >= started_ms", name="turn_span"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE")
    )
    turn_index: Mapped[int] = mapped_column(SmallInteger)
    speaker: Mapped[TurnSpeaker] = mapped_column(pg_enum(TurnSpeaker, "turn_speaker"))
    text: Mapped[str | None] = mapped_column(Text)
    started_ms: Mapped[int] = mapped_column(Integer)
    ended_ms: Mapped[int | None] = mapped_column(Integer)
    truncated_at_ms: Mapped[int | None] = mapped_column(Integer)
    was_interrupted: Mapped[bool] = mapped_column(server_default=sql_text("false"))
    flags: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    audio_object_key: Mapped[str | None] = mapped_column(Text)
    words: Mapped[list[Any] | None]
    criterion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rubric_criteria.id"))
    stt_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    stt_model: Mapped[str | None] = mapped_column(Text)
    stt_tail_ms: Mapped[int | None] = mapped_column(Integer)
    llm_ttft_ms: Mapped[int | None] = mapped_column(Integer)
    tts_first_sentence_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()
