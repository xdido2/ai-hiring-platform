"""documents

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28 11:16:08.731425
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
import pgvector.sqlalchemy
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enum types are created explicitly: Alembic would otherwise emit CREATE
    # TYPE once per table using them and fail on the second (migrations/README).
    postgresql.ENUM('job_spec', 'reference', 'rubric_source', 'resume', name='document_kind').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('trusted', 'untrusted', name='trust_level').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('uploaded', 'parsing', 'parsed', 'indexing', 'indexed', 'failed', name='document_status').create(op.get_bind(), checkfirst=False)
    op.create_table('documents',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('kind', postgresql.ENUM(name='document_kind', create_type=False), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=True),
    sa.Column('uploaded_by', sa.UUID(), nullable=False),
    sa.Column('filename', sa.Text(), nullable=False),
    sa.Column('mime_type', sa.Text(), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('storage_bucket', sa.Text(), nullable=False),
    sa.Column('storage_key', sa.Text(), nullable=False),
    sa.Column('checksum_sha256', sa.Text(), nullable=False),
    sa.Column('trust_level', postgresql.ENUM(name='trust_level', create_type=False), nullable=False),
    sa.Column('status', postgresql.ENUM(name='document_status', create_type=False), server_default=sa.text("'uploaded'"), nullable=False),
    sa.Column('detected_language', sa.Text(), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=True),
    sa.Column('sanitation_report', sa.Text(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('indexed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_documents_job_id_jobs')),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], name=op.f('fk_documents_uploaded_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_documents'))
    )
    op.create_index('ix_documents_checksum', 'documents', ['checksum_sha256'], unique=False)
    op.create_index('ix_documents_job_kind_status', 'documents', ['job_id', 'kind', 'status'], unique=False)
    op.create_index('ux_documents_checksum_job', 'documents', ['kind', 'job_id', 'checksum_sha256'], unique=True, postgresql_where=sa.text("kind <> 'resume'"))
    op.create_index('ux_documents_checksum_resume', 'documents', ['uploaded_by', 'checksum_sha256'], unique=True, postgresql_where=sa.text("kind = 'resume'"))
    op.create_table('document_chunks',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('document_id', sa.UUID(), nullable=False),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('content_tsv', postgresql.TSVECTOR(), sa.Computed("to_tsvector('simple', content)", persisted=True), nullable=True),
    sa.Column('token_count', sa.Integer(), nullable=False),
    sa.Column('page_from', sa.Integer(), nullable=True),
    sa.Column('page_to', sa.Integer(), nullable=True),
    sa.Column('section_path', sa.Text(), nullable=True),
    sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
    sa.Column('embedding_model', sa.Text(), nullable=True),
    sa.Column('embedding_version', sa.SmallInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['document_id'], ['documents.id'], name=op.f('fk_document_chunks_document_id_documents'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_document_chunks'))
    )
    op.create_index('ix_chunks_embedding', 'document_chunks', ['embedding'], unique=False, postgresql_using='hnsw', postgresql_ops={'embedding': 'vector_cosine_ops'})
    op.create_index('ix_chunks_tsv', 'document_chunks', ['content_tsv'], unique=False, postgresql_using='gin')
    op.create_index('uq_chunk_index', 'document_chunks', ['document_id', 'chunk_index'], unique=True)


def downgrade() -> None:
    op.drop_index('uq_chunk_index', table_name='document_chunks')
    op.drop_index('ix_chunks_tsv', table_name='document_chunks', postgresql_using='gin')
    op.drop_index('ix_chunks_embedding', table_name='document_chunks', postgresql_using='hnsw', postgresql_ops={'embedding': 'vector_cosine_ops'})
    op.drop_table('document_chunks')
    op.drop_index('ux_documents_checksum_resume', table_name='documents', postgresql_where=sa.text("kind = 'resume'"))
    op.drop_index('ux_documents_checksum_job', table_name='documents', postgresql_where=sa.text("kind <> 'resume'"))
    op.drop_index('ix_documents_job_kind_status', table_name='documents')
    op.drop_index('ix_documents_checksum', table_name='documents')
    op.drop_table('documents')
    postgresql.ENUM(name='document_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='trust_level').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='document_kind').drop(op.get_bind(), checkfirst=True)
