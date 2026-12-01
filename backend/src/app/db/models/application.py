"""`applications` + `interview_invites`.

`applications.candidate_user_id` is the authorization boundary for the whole
candidate surface: every candidate-facing query filters on it (FR-A-02).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ForeignKey, Index, Numeric, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk
from app.db.models.enums import ApplicationSource, ApplicationStage, pg_enum


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("job_id", "candidate_user_id", name="uq_application"),
        Index("ix_applications_board", "job_id", "stage", "created_at"),
        Index("ix_applications_candidate", "candidate_user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"))
    candidate_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Only a review_decisions row may move this to shortlisted or rejected
    # (FR-F-01); services/reviews.py is the one writer of those values.
    stage: Mapped[ApplicationStage] = mapped_column(
        pg_enum(ApplicationStage, "application_stage"), server_default=text("'applied'")
    )
    resume_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"))
    cv_profile: Mapped[dict[str, Any] | None]
    probing_topics: Mapped[list[Any] | None]
    cv_match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    source: Mapped[ApplicationSource] = mapped_column(
        pg_enum(ApplicationSource, "application_source"), server_default=text("'self_apply'")
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class InterviewInvite(Base):
    __tablename__ = "interview_invites"
    __table_args__ = (Index("ix_invites_application", "application_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    # sha256 of the raw token. The raw token is returned once and never
    # stored, so a database dump hands over no working interview links.
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created_at()
