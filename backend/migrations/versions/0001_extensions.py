"""Extensions only.

Revision ID: 0001
Revises:
Create Date: 2026-11-28

Their own revision, so a migration creating a `vector` column can never race
the extension that defines the type. citext is for users.email, vector for
document_chunks.embedding. gen_random_uuid() is core since Postgres 13.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS vector")
    op.execute("DROP EXTENSION IF EXISTS citext")
