"""intake interview grading decisions

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-28 11:16:26.926160
"""

from collections.abc import Sequence

import pgvector.sqlalchemy  # noqa: F401  (vector columns render as pgvector types)
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enum types are created explicitly: Alembic would otherwise emit CREATE
    # TYPE once per table using them and fail on the second (migrations/README).
    postgresql.ENUM('applied', 'invited', 'screening_in_progress', 'pending_review', 'shortlisted', 'rejected', name='application_stage').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('self_apply', 'bulk_import', name='application_source').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('user', 'assistant', name='message_role').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('text', 'voice', name='message_modality').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('pending', 'active', 'disconnected', 'completed', 'abandoned', 'expired', name='session_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('intro', 'cv_probe', 'rubric_topics', 'follow_up', 'wrap_up', 'ended', name='interview_phase').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('pending', 'finalizing', 'ready', 'failed', name='recording_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('completed', 'budget_exhausted', 'candidate_left', 'timeout', 'error', 'aborted_by_recruiter', name='session_end_reason').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('queued', 'running', 'awaiting_review', 'succeeded', 'failed', name='grading_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('advance', 'reject', 'borderline', name='grading_recommendation').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('interviewer', 'candidate', 'system', name='turn_speaker').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('met', 'partially_met', 'not_met', 'not_assessed', name='criterion_verdict').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('approve_ai', 'override_advance', 'override_reject', 'shortlist', 'reject', name='review_decision').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('transcript', 'resume', 'reference_doc', name='evidence_source').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('verified_exact', 'verified_fuzzy', 'unverified', name='verification_status').create(op.get_bind(), checkfirst=False)
    postgresql.ENUM('strength', 'gap', name='highlight_kind').create(op.get_bind(), checkfirst=False)
    op.create_table('audit_log',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('actor_user_id', sa.UUID(), nullable=True),
    sa.Column('actor_role', postgresql.ENUM(name='user_role', create_type=False), nullable=True),
    sa.Column('action', sa.Text(), nullable=False),
    sa.Column('entity_type', sa.Text(), nullable=False),
    sa.Column('entity_id', sa.UUID(), nullable=True),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('ip', postgresql.INET(), nullable=True),
    sa.Column('user_agent', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], name=op.f('fk_audit_log_actor_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_index('ix_audit_actor', 'audit_log', ['actor_user_id', 'created_at'], unique=False)
    op.create_index('ix_audit_entity', 'audit_log', ['entity_type', 'entity_id', 'created_at'], unique=False)
    op.create_table('assistant_conversations',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('recruiter_user_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=True),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_assistant_conversations_job_id_jobs')),
    sa.ForeignKeyConstraint(['recruiter_user_id'], ['users.id'], name=op.f('fk_assistant_conversations_recruiter_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assistant_conversations'))
    )
    op.create_index('ix_conversations_recruiter', 'assistant_conversations', ['recruiter_user_id', 'created_at'], unique=False)
    op.create_table('applications',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('candidate_user_id', sa.UUID(), nullable=False),
    sa.Column('stage', postgresql.ENUM(name='application_stage', create_type=False), server_default=sa.text("'applied'"), nullable=False),
    sa.Column('resume_document_id', sa.UUID(), nullable=True),
    sa.Column('cv_profile', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('probing_topics', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('cv_match_score', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('source', postgresql.ENUM(name='application_source', create_type=False), server_default=sa.text("'self_apply'"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['candidate_user_id'], ['users.id'], name=op.f('fk_applications_candidate_user_id_users')),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_applications_job_id_jobs')),
    sa.ForeignKeyConstraint(['resume_document_id'], ['documents.id'], name=op.f('fk_applications_resume_document_id_documents')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_applications')),
    sa.UniqueConstraint('job_id', 'candidate_user_id', name='uq_application')
    )
    op.create_index('ix_applications_board', 'applications', ['job_id', 'stage', 'created_at'], unique=False)
    op.create_index('ix_applications_candidate', 'applications', ['candidate_user_id'], unique=False)
    op.create_table('assistant_messages',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('conversation_id', sa.UUID(), nullable=False),
    sa.Column('role', postgresql.ENUM(name='message_role', create_type=False), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('citations', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('modality', postgresql.ENUM(name='message_modality', create_type=False), server_default=sa.text("'text'"), nullable=False),
    sa.Column('audio_object_key', sa.Text(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['assistant_conversations.id'], name=op.f('fk_assistant_messages_conversation_id_assistant_conversations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assistant_messages'))
    )
    op.create_index('ix_messages_conversation', 'assistant_messages', ['conversation_id', 'created_at'], unique=False)
    op.create_table('interview_invites',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('application_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_interview_invites_application_id_applications'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_interview_invites_created_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_interview_invites')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_interview_invites_token_hash'))
    )
    op.create_index('ix_invites_application', 'interview_invites', ['application_id', 'created_at'], unique=False)
    op.create_table('interview_sessions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('application_id', sa.UUID(), nullable=False),
    sa.Column('rubric_id', sa.UUID(), nullable=False),
    sa.Column('status', postgresql.ENUM(name='session_status', create_type=False), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('consent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('phase', postgresql.ENUM(name='interview_phase', create_type=False), server_default=sa.text("'intro'"), nullable=False),
    sa.Column('thread_id', sa.Text(), nullable=False),
    sa.Column('language', postgresql.ENUM(name='interview_language', create_type=False), nullable=False),
    sa.Column('mode', postgresql.ENUM(name='interview_mode', create_type=False), nullable=False),
    sa.Column('effective_mode', postgresql.ENUM(name='interview_mode', create_type=False), nullable=False),
    sa.Column('max_turns', sa.SmallInteger(), nullable=False),
    sa.Column('max_duration_sec', sa.Integer(), nullable=False),
    sa.Column('turn_count', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('elapsed_sec', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('reconnect_count', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('llm_prompt_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('llm_completion_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('stt_billed_seconds', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('tts_characters', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('provider_cost_usd', sa.Numeric(precision=10, scale=6), server_default=sa.text('0'), nullable=False),
    sa.Column('recording_object_key', sa.Text(), nullable=True),
    sa.Column('recording_status', postgresql.ENUM(name='recording_status', create_type=False), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('recording_duration_ms', sa.Integer(), nullable=True),
    sa.Column('end_reason', postgresql.ENUM(name='session_end_reason', create_type=False), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status = 'pending' OR consent_at IS NOT NULL", name=op.f('ck_interview_sessions_consent_before_capture')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_interview_sessions_application_id_applications')),
    sa.ForeignKeyConstraint(['rubric_id'], ['rubrics.id'], name=op.f('fk_interview_sessions_rubric_id_rubrics')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_interview_sessions')),
    sa.UniqueConstraint('thread_id', name=op.f('uq_interview_sessions_thread_id'))
    )
    op.create_index('ix_sessions_application', 'interview_sessions', ['application_id', 'started_at'], unique=False)
    op.create_index('ix_sessions_reaper', 'interview_sessions', ['status', 'last_activity_at'], unique=False)
    op.create_index('ux_sessions_one_live_per_application', 'interview_sessions', ['application_id'], unique=True, postgresql_where=sa.text("status IN ('pending', 'active', 'disconnected')"))
    op.create_table('grading_runs',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('rubric_id', sa.UUID(), nullable=False),
    sa.Column('status', postgresql.ENUM(name='grading_status', create_type=False), server_default=sa.text("'queued'"), nullable=False),
    sa.Column('idempotency_key', sa.Text(), nullable=False),
    sa.Column('thread_id', sa.Text(), nullable=True),
    sa.Column('attempt', sa.SmallInteger(), server_default=sa.text('1'), nullable=False),
    sa.Column('transcript_checksum', sa.Text(), nullable=True),
    sa.Column('llm_model', sa.Text(), nullable=True),
    sa.Column('prompt_version', sa.Text(), nullable=True),
    sa.Column('temperature', sa.Numeric(precision=3, scale=2), nullable=True),
    sa.Column('seed', sa.Integer(), nullable=True),
    sa.Column('overall_score', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('recommendation', postgresql.ENUM(name='grading_recommendation', create_type=False), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('llm_prompt_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('llm_completion_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('provider_cost_usd', sa.Numeric(precision=10, scale=6), server_default=sa.text('0'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['rubric_id'], ['rubrics.id'], name=op.f('fk_grading_runs_rubric_id_rubrics')),
    sa.ForeignKeyConstraint(['session_id'], ['interview_sessions.id'], name=op.f('fk_grading_runs_session_id_interview_sessions')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_grading_runs')),
    sa.UniqueConstraint('idempotency_key', name=op.f('uq_grading_runs_idempotency_key')),
    sa.UniqueConstraint('thread_id', name=op.f('uq_grading_runs_thread_id'))
    )
    op.create_index('ix_grading_latest', 'grading_runs', ['session_id', 'started_at'], unique=False)
    op.create_index('ix_grading_pickup', 'grading_runs', ['status'], unique=False, postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.create_index('ux_grading_one_inflight_per_session', 'grading_runs', ['session_id'], unique=True, postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.create_table('interview_turns',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('turn_index', sa.SmallInteger(), nullable=False),
    sa.Column('speaker', postgresql.ENUM(name='turn_speaker', create_type=False), nullable=False),
    sa.Column('text', sa.Text(), nullable=True),
    sa.Column('started_ms', sa.Integer(), nullable=False),
    sa.Column('ended_ms', sa.Integer(), nullable=True),
    sa.Column('truncated_at_ms', sa.Integer(), nullable=True),
    sa.Column('was_interrupted', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('flags', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('audio_object_key', sa.Text(), nullable=True),
    sa.Column('words', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('criterion_id', sa.UUID(), nullable=True),
    sa.Column('stt_confidence', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('stt_model', sa.Text(), nullable=True),
    sa.Column('stt_tail_ms', sa.Integer(), nullable=True),
    sa.Column('llm_ttft_ms', sa.Integer(), nullable=True),
    sa.Column('tts_first_sentence_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('ended_ms IS NULL OR ended_ms >= started_ms', name=op.f('ck_interview_turns_turn_span')),
    sa.ForeignKeyConstraint(['criterion_id'], ['rubric_criteria.id'], name=op.f('fk_interview_turns_criterion_id_rubric_criteria')),
    sa.ForeignKeyConstraint(['session_id'], ['interview_sessions.id'], name=op.f('fk_interview_turns_session_id_interview_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_interview_turns')),
    sa.UniqueConstraint('session_id', 'turn_index', name='uq_turn_index')
    )
    op.create_index('ix_turns_flags', 'interview_turns', ['flags'], unique=False, postgresql_using='gin')
    op.create_index('ix_turns_playback', 'interview_turns', ['session_id', 'started_ms'], unique=False)
    op.create_index('ix_turns_text_tsv', 'interview_turns', [sa.literal_column("to_tsvector('simple', coalesce(text, ''))")], unique=False, postgresql_using='gin')
    op.create_table('criterion_scores',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('grading_run_id', sa.UUID(), nullable=False),
    sa.Column('criterion_id', sa.UUID(), nullable=False),
    sa.Column('score', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('max_score', sa.SmallInteger(), nullable=False),
    sa.Column('verdict', postgresql.ENUM(name='criterion_verdict', create_type=False), nullable=False),
    sa.Column('confidence', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('needs_review', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(verdict = 'met' AND score = max_score) OR (verdict = 'partially_met' AND score = round(max_score / 2.0, 2)) OR (verdict = 'not_met' AND score = 0) OR (verdict = 'not_assessed' AND score IS NULL)", name=op.f('ck_criterion_scores_score_from_verdict')),
    sa.ForeignKeyConstraint(['criterion_id'], ['rubric_criteria.id'], name=op.f('fk_criterion_scores_criterion_id_rubric_criteria')),
    sa.ForeignKeyConstraint(['grading_run_id'], ['grading_runs.id'], name=op.f('fk_criterion_scores_grading_run_id_grading_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_criterion_scores')),
    sa.UniqueConstraint('grading_run_id', 'criterion_id', name='uq_score_per_criterion')
    )
    op.create_index('ix_scores_borderline', 'criterion_scores', ['grading_run_id'], unique=False, postgresql_where=sa.text('needs_review'))
    op.create_table('review_decisions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('application_id', sa.UUID(), nullable=False),
    sa.Column('grading_run_id', sa.UUID(), nullable=True),
    sa.Column('reviewer_user_id', sa.UUID(), nullable=False),
    sa.Column('decision', postgresql.ENUM(name='review_decision', create_type=False), nullable=False),
    sa.Column('previous_stage', postgresql.ENUM(name='application_stage', create_type=False), nullable=False),
    sa.Column('new_stage', postgresql.ENUM(name='application_stage', create_type=False), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_review_decisions_application_id_applications')),
    sa.ForeignKeyConstraint(['grading_run_id'], ['grading_runs.id'], name=op.f('fk_review_decisions_grading_run_id_grading_runs')),
    sa.ForeignKeyConstraint(['reviewer_user_id'], ['users.id'], name=op.f('fk_review_decisions_reviewer_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_review_decisions'))
    )
    op.create_index('ix_decisions_application', 'review_decisions', ['application_id', 'created_at'], unique=False)
    op.create_table('criterion_overrides',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('criterion_score_id', sa.UUID(), nullable=False),
    sa.Column('reviewer_user_id', sa.UUID(), nullable=False),
    sa.Column('verdict', postgresql.ENUM(name='criterion_verdict', create_type=False), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['criterion_score_id'], ['criterion_scores.id'], name=op.f('fk_criterion_overrides_criterion_score_id_criterion_scores'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['reviewer_user_id'], ['users.id'], name=op.f('fk_criterion_overrides_reviewer_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_criterion_overrides'))
    )
    op.create_index('ix_overrides_score', 'criterion_overrides', ['criterion_score_id', 'created_at'], unique=False)
    op.create_table('evidence',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('criterion_score_id', sa.UUID(), nullable=False),
    sa.Column('source', postgresql.ENUM(name='evidence_source', create_type=False), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('turn_id', sa.UUID(), nullable=True),
    sa.Column('start_ms', sa.Integer(), nullable=True),
    sa.Column('end_ms', sa.Integer(), nullable=True),
    sa.Column('document_chunk_id', sa.UUID(), nullable=True),
    sa.Column('match_offset', sa.Integer(), nullable=True),
    sa.Column('match_score', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('verification', postgresql.ENUM(name='verification_status', create_type=False), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(source = 'transcript' AND turn_id IS NOT NULL AND start_ms IS NOT NULL AND end_ms IS NOT NULL AND document_chunk_id IS NULL) OR (source IN ('resume', 'reference_doc') AND document_chunk_id IS NOT NULL AND turn_id IS NULL)", name=op.f('ck_evidence_evidence_target')),
    sa.ForeignKeyConstraint(['criterion_score_id'], ['criterion_scores.id'], name=op.f('fk_evidence_criterion_score_id_criterion_scores'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['document_chunk_id'], ['document_chunks.id'], name=op.f('fk_evidence_document_chunk_id_document_chunks')),
    sa.ForeignKeyConstraint(['turn_id'], ['interview_turns.id'], name=op.f('fk_evidence_turn_id_interview_turns')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evidence'))
    )
    op.create_index('ix_evidence_score', 'evidence', ['criterion_score_id'], unique=False)
    op.create_index('ix_evidence_turn', 'evidence', ['turn_id'], unique=False)
    op.create_table('run_highlights',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('grading_run_id', sa.UUID(), nullable=False),
    sa.Column('criterion_score_id', sa.UUID(), nullable=False),
    sa.Column('kind', postgresql.ENUM(name='highlight_kind', create_type=False), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('order_index', sa.SmallInteger(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['criterion_score_id'], ['criterion_scores.id'], name=op.f('fk_run_highlights_criterion_score_id_criterion_scores'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['grading_run_id'], ['grading_runs.id'], name=op.f('fk_run_highlights_grading_run_id_grading_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_run_highlights'))
    )
    op.create_index('ix_highlights_run', 'run_highlights', ['grading_run_id', 'kind', 'order_index'], unique=False)
    op.create_index('ix_highlights_score', 'run_highlights', ['criterion_score_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_highlights_score', table_name='run_highlights')
    op.drop_index('ix_highlights_run', table_name='run_highlights')
    op.drop_table('run_highlights')
    op.drop_index('ix_evidence_turn', table_name='evidence')
    op.drop_index('ix_evidence_score', table_name='evidence')
    op.drop_table('evidence')
    op.drop_index('ix_overrides_score', table_name='criterion_overrides')
    op.drop_table('criterion_overrides')
    op.drop_index('ix_decisions_application', table_name='review_decisions')
    op.drop_table('review_decisions')
    op.drop_index('ix_scores_borderline', table_name='criterion_scores', postgresql_where=sa.text('needs_review'))
    op.drop_table('criterion_scores')
    op.drop_index('ix_turns_text_tsv', table_name='interview_turns', postgresql_using='gin')
    op.drop_index('ix_turns_playback', table_name='interview_turns')
    op.drop_index('ix_turns_flags', table_name='interview_turns', postgresql_using='gin')
    op.drop_table('interview_turns')
    op.drop_index('ux_grading_one_inflight_per_session', table_name='grading_runs', postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.drop_index('ix_grading_pickup', table_name='grading_runs', postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.drop_index('ix_grading_latest', table_name='grading_runs')
    op.drop_table('grading_runs')
    op.drop_index('ux_sessions_one_live_per_application', table_name='interview_sessions', postgresql_where=sa.text("status IN ('pending', 'active', 'disconnected')"))
    op.drop_index('ix_sessions_reaper', table_name='interview_sessions')
    op.drop_index('ix_sessions_application', table_name='interview_sessions')
    op.drop_table('interview_sessions')
    op.drop_index('ix_invites_application', table_name='interview_invites')
    op.drop_table('interview_invites')
    op.drop_index('ix_messages_conversation', table_name='assistant_messages')
    op.drop_table('assistant_messages')
    op.drop_index('ix_applications_candidate', table_name='applications')
    op.drop_index('ix_applications_board', table_name='applications')
    op.drop_table('applications')
    op.drop_index('ix_conversations_recruiter', table_name='assistant_conversations')
    op.drop_table('assistant_conversations')
    op.drop_index('ix_audit_entity', table_name='audit_log')
    op.drop_index('ix_audit_actor', table_name='audit_log')
    op.drop_table('audit_log')
    postgresql.ENUM(name='highlight_kind').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='verification_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='evidence_source').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='review_decision').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='criterion_verdict').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='turn_speaker').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='grading_recommendation').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='grading_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='session_end_reason').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='recording_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='interview_phase').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='session_status').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='message_modality').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='message_role').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='application_source').drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name='application_stage').drop(op.get_bind(), checkfirst=True)
