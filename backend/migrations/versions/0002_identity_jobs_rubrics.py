"""identity jobs rubrics

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-28 11:14:27.902498
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enum types are created explicitly: Alembic would otherwise emit CREATE
    # TYPE once per table using them and fail on the second (migrations/README).
    postgresql.ENUM('recruiter', 'hiring_manager', 'candidate', name='user_role').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('draft', 'open', 'paused', 'closed', name='job_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('en', 'ru', 'uz', name='interview_language').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('voice', 'text', name='interview_mode').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('draft', 'active', 'archived', name='rubric_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('required_skill', 'must_check_topic', 'red_flag', name='criterion_kind').create(op.get_bind(), checkfirst=False)
    op.create_table('users',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=True),
    sa.Column('role', postgresql.ENUM(name='user_role', create_type=False), nullable=False),
    sa.Column('full_name', sa.Text(), nullable=False),
    sa.Column('locale', sa.Text(), server_default=sa.text("'en'"), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('jobs',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('status', postgresql.ENUM(name='job_status', create_type=False), server_default=sa.text("'draft'"), nullable=False),
    sa.Column('interview_language', postgresql.ENUM(name='interview_language', create_type=False), nullable=False),
    sa.Column('interview_mode', postgresql.ENUM(name='interview_mode', create_type=False), server_default=sa.text("'voice'"), nullable=False),
    sa.Column('interviewer_voice_id', sa.Text(), nullable=True),
    sa.Column('interviewer_persona', sa.Text(), nullable=True),
    sa.Column('max_turns', sa.SmallInteger(), nullable=False),
    sa.Column('max_duration_sec', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('max_duration_sec BETWEEN 60 AND 5400', name=op.f('ck_jobs_time_budget')),
    sa.CheckConstraint('max_turns BETWEEN 1 AND 60', name=op.f('ck_jobs_turn_budget')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_jobs_created_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_jobs'))
    )
    op.create_index('ix_jobs_status_created', 'jobs', ['status', 'created_at'], unique=False)
    op.create_table('rubrics',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', postgresql.ENUM(name='rubric_status', create_type=False), server_default=sa.text("'draft'"), nullable=False),
    sa.Column('pass_threshold', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('scoring_notes', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_rubrics_created_by_users')),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_rubrics_job_id_jobs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rubrics')),
    sa.UniqueConstraint('job_id', 'version', name='uq_rubric_version')
    )
    op.create_index('ix_rubrics_job', 'rubrics', ['job_id'], unique=False)
    op.create_index('ux_rubrics_one_active_per_job', 'rubrics', ['job_id'], unique=True, postgresql_where=sa.text("status = 'active'"))
    op.create_table('rubric_criteria',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('rubric_id', sa.UUID(), nullable=False),
    sa.Column('code', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('kind', postgresql.ENUM(name='criterion_kind', create_type=False), nullable=False),
    sa.Column('weight', sa.Numeric(precision=5, scale=4), nullable=False),
    sa.Column('max_score', sa.SmallInteger(), server_default=sa.text('5'), nullable=False),
    sa.Column('probe_hint', sa.Text(), nullable=True),
    sa.Column('order_index', sa.SmallInteger(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('max_score > 0', name=op.f('ck_rubric_criteria_max_score')),
    sa.CheckConstraint('weight > 0 AND weight <= 1', name=op.f('ck_rubric_criteria_weight')),
    sa.ForeignKeyConstraint(['rubric_id'], ['rubrics.id'], name=op.f('fk_rubric_criteria_rubric_id_rubrics'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rubric_criteria')),
    sa.UniqueConstraint('rubric_id', 'code', name='uq_criterion_code')
    )
    op.create_index('ix_criteria_order', 'rubric_criteria', ['rubric_id', 'order_index'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_criteria_order', table_name='rubric_criteria')
    op.drop_table('rubric_criteria')
    op.drop_index('ux_rubrics_one_active_per_job', table_name='rubrics', postgresql_where=sa.text("status = 'active'"))
    op.drop_index('ix_rubrics_job', table_name='rubrics')
    op.drop_table('rubrics')
    op.drop_index('ix_jobs_status_created', table_name='jobs')
    op.drop_table('jobs')
    op.drop_table('users')
    postgresql.ENUM(name='criterion_kind').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='rubric_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='interview_mode').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='interview_language').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='job_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='user_role').drop(op.get_bind(), checkfirst=True)
