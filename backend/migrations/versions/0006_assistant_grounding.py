"""Assistant replies say what they rest on. Hand-written (new enum type).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28

Until now the UI inferred "no source" from an empty citation list, which made
a greeting look like a failed search. `grounding` is set by the service for
every assistant reply: `cited`, `no_source` or `conversational` (FR-G-05).
Existing assistant rows are backfilled from their citations.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    postgresql.ENUM("cited", "no_source", "conversational", name="assistant_grounding").create(
        op.get_bind(), checkfirst=False
    )
    op.add_column(
        "assistant_messages",
        sa.Column(
            "grounding",
            postgresql.ENUM(name="assistant_grounding", create_type=False),
            nullable=True,
        ),
    )
    op.execute(
        """
        UPDATE assistant_messages
        SET grounding = CASE
            WHEN jsonb_array_length(coalesce(citations, '[]'::jsonb)) > 0 THEN 'cited'
            ELSE 'no_source'
        END::assistant_grounding
        WHERE role = 'assistant'
        """
    )


def downgrade() -> None:
    op.drop_column("assistant_messages", "grounding")
    postgresql.ENUM(name="assistant_grounding").drop(op.get_bind(), checkfirst=True)
