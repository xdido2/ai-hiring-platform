"""`rubrics` + `rubric_criteria`: versioned, never edited in place (FR-B-03).

Editing an active rubric creates version + 1; `interview_sessions.rubric_id`
pins the version a candidate was actually graded against.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import CriterionKind, RubricStatus, pg_enum


class Rubric(Base):
    __tablename__ = "rubrics"
    __table_args__ = (
        UniqueConstraint("job_id", "version", name="uq_rubric_version"),
        Index("ix_rubrics_job", "job_id"),
        # FR-B-04: at most one active rubric per job, enforced by the database,
        # so two concurrent activations cannot both win.
        Index(
            "ux_rubrics_one_active_per_job",
            "job_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[RubricStatus] = mapped_column(
        pg_enum(RubricStatus, "rubric_status"), server_default=text("'draft'")
    )
    pass_threshold: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    scoring_notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created_at()
    activated_at: Mapped[datetime | None]

    criteria: Mapped[list[RubricCriterion]] = relationship(
        order_by="RubricCriterion.order_index", lazy="raise"
    )


class RubricCriterion(Base):
    __tablename__ = "rubric_criteria"
    __table_args__ = (
        UniqueConstraint("rubric_id", "code", name="uq_criterion_code"),
        Index("ix_criteria_order", "rubric_id", "order_index"),
        CheckConstraint("weight > 0 AND weight <= 1", name="weight"),
        CheckConstraint("max_score > 0", name="max_score"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    rubric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubrics.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[CriterionKind] = mapped_column(pg_enum(CriterionKind, "criterion_kind"))
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    max_score: Mapped[int] = mapped_column(SmallInteger, server_default=text("5"))
    probe_hint: Mapped[str | None] = mapped_column(Text)
    order_index: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = created_at()
