"""Recruiter assistant threads (FR-G-05..07)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import AssistantGrounding, MessageModality, MessageRole, pg_enum


class AssistantConversation(Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (Index("ix_conversations_recruiter", "recruiter_user_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    recruiter_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id"))
    title: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (Index("ix_messages_conversation", "conversation_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="CASCADE")
    )
    role: Mapped[MessageRole] = mapped_column(pg_enum(MessageRole, "message_role"))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[Any] | None]
    modality: Mapped[MessageModality] = mapped_column(
        pg_enum(MessageModality, "message_modality"), server_default=text("'text'")
    )
    audio_object_key: Mapped[str | None] = mapped_column(Text)
    grounding: Mapped[AssistantGrounding | None] = mapped_column(
        pg_enum(AssistantGrounding, "assistant_grounding")
    )  # assistant replies only
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()
