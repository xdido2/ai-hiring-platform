"""`review_decisions`: the only path to a terminal stage (FR-F-01).

Append-only: no updated_at, no deletes. A recruiter changing their mind
inserts a second row.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import ApplicationStage, ReviewDecision, pg_enum


class ReviewDecisionRow(Base):
    __tablename__ = "review_decisions"
    __table_args__ = (Index("ix_decisions_application", "application_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"))
    grading_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("grading_runs.id"))
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[ReviewDecision] = mapped_column(pg_enum(ReviewDecision, "review_decision"))
    previous_stage: Mapped[ApplicationStage] = mapped_column(
        pg_enum(ApplicationStage, "application_stage")
    )
    new_stage: Mapped[ApplicationStage] = mapped_column(
        pg_enum(ApplicationStage, "application_stage")
    )
    reason: Mapped[str] = mapped_column(Text)  # NOT NULL: an override without a reason is not one
    created_at: Mapped[datetime] = created_at()
