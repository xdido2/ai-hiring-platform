"""The scorecard: grading_runs -> criterion_scores -> evidence, plus highlights.

The chain highlight -> score -> evidence -> quote with a timestamp is
structural, so "every strength links to evidence" (FR-E-05) is a schema
property, not a promise. The cross-table rule "a scored criterion has at least
one verified evidence row" is the deferrable constraint trigger in
migration 0005.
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
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import (
    CriterionVerdict,
    EvidenceSource,
    GradingRecommendation,
    GradingStatus,
    HighlightKind,
    VerificationStatus,
    pg_enum,
)


class GradingRun(Base):
    __tablename__ = "grading_runs"
    __table_args__ = (
        Index("ix_grading_latest", "session_id", "started_at"),
        Index(
            "ix_grading_pickup",
            "status",
            postgresql_where=sql_text("status IN ('queued', 'running')"),
        ),
        # FR-E-02 / EC-C-03: one in-flight run per session, whatever its key.
        Index(
            "ux_grading_one_inflight_per_session",
            "session_id",
            unique=True,
            postgresql_where=sql_text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interview_sessions.id"))
    rubric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubrics.id"))
    status: Mapped[GradingStatus] = mapped_column(
        pg_enum(GradingStatus, "grading_status"), server_default=sql_text("'queued'")
    )
    # hash(session, rubric, transcript checksum, prompt version): derived, not
    # random, so a retried job collides instead of writing a second scorecard.
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    thread_id: Mapped[str | None] = mapped_column(Text, unique=True)
    attempt: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("1"))
    transcript_checksum: Mapped[str | None] = mapped_column(Text)
    llm_model: Mapped[str | None] = mapped_column(Text)  # the model that answered (FAIR-15)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    temperature: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    seed: Mapped[int | None] = mapped_column(Integer)
    overall_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    recommendation: Mapped[GradingRecommendation | None] = mapped_column(
        pg_enum(GradingRecommendation, "grading_recommendation")
    )
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    llm_prompt_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    llm_completion_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    provider_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), server_default=sql_text("0"))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created_at()


class CriterionScore(Base):
    __tablename__ = "criterion_scores"
    __table_args__ = (
        UniqueConstraint("grading_run_id", "criterion_id", name="uq_score_per_criterion"),
        Index("ix_scores_borderline", "grading_run_id", postgresql_where=sql_text("needs_review")),
        # FR-E-07: the model emits a verdict, never a number. The score is a
        # fixed function of the verdict, and the database refuses anything else.
        CheckConstraint(
            "(verdict = 'met' AND score = max_score)"
            " OR (verdict = 'partially_met' AND score = round(max_score / 2.0, 2))"
            " OR (verdict = 'not_met' AND score = 0)"
            " OR (verdict = 'not_assessed' AND score IS NULL)",
            name="score_from_verdict",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    grading_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("grading_runs.id", ondelete="CASCADE")
    )
    criterion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubric_criteria.id"))
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    max_score: Mapped[int] = mapped_column(SmallInteger)
    verdict: Mapped[CriterionVerdict] = mapped_column(
        pg_enum(CriterionVerdict, "criterion_verdict")
    )
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    needs_review: Mapped[bool] = mapped_column(server_default=sql_text("false"))
    rationale: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class RunHighlight(Base):
    __tablename__ = "run_highlights"
    __table_args__ = (
        Index("ix_highlights_run", "grading_run_id", "kind", "order_index"),
        Index("ix_highlights_score", "criterion_score_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    grading_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("grading_runs.id", ondelete="CASCADE")
    )
    # NOT NULL is the point of this table: a strength that belongs to no
    # criterion is an impression (FAIR-02).
    criterion_score_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("criterion_scores.id", ondelete="CASCADE")
    )
    kind: Mapped[HighlightKind] = mapped_column(pg_enum(HighlightKind, "highlight_kind"))
    text: Mapped[str] = mapped_column(Text)
    order_index: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = created_at()


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        Index("ix_evidence_score", "criterion_score_id"),
        Index("ix_evidence_turn", "turn_id"),
        # The shape must match the source: a transcript quote carries a turn
        # and offsets and no chunk; a document quote carries a chunk and no turn.
        CheckConstraint(
            "(source = 'transcript' AND turn_id IS NOT NULL AND start_ms IS NOT NULL"
            " AND end_ms IS NOT NULL AND document_chunk_id IS NULL)"
            " OR (source IN ('resume', 'reference_doc') AND document_chunk_id IS NOT NULL"
            " AND turn_id IS NULL)",
            name="evidence_target",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    criterion_score_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("criterion_scores.id", ondelete="CASCADE")
    )
    source: Mapped[EvidenceSource] = mapped_column(pg_enum(EvidenceSource, "evidence_source"))
    quote: Mapped[str] = mapped_column(Text)
    turn_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("interview_turns.id"))
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    document_chunk_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_chunks.id"))
    match_offset: Mapped[int | None] = mapped_column(Integer)
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    verification: Mapped[VerificationStatus] = mapped_column(
        pg_enum(VerificationStatus, "verification_status")
    )
    created_at: Mapped[datetime] = created_at()


class CriterionOverride(Base):
    """A recruiter's verdict override (FR-F-02). Not in the ERD (deviation #12).

    The AI's criterion_scores row is never modified: the scorecard shows both,
    with who and why, which is exactly what FR-F-02 asks for. Append-only.
    """

    __tablename__ = "criterion_overrides"
    __table_args__ = (Index("ix_overrides_score", "criterion_score_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    criterion_score_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("criterion_scores.id", ondelete="CASCADE")
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    verdict: Mapped[CriterionVerdict] = mapped_column(
        pg_enum(CriterionVerdict, "criterion_verdict")
    )
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
