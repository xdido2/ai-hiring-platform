"""Integrity rules a column CHECK cannot express. Hand-written.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28

1. "A score cannot exist without evidence" (FR-E-05, erd.md) is a cardinality
   rule across two tables. A DEFERRABLE INITIALLY DEFERRED constraint trigger
   checks it at COMMIT, so the grading transaction can insert the score first
   and its evidence second. "Evidence" means *verified* evidence: an
   unverified quote can only support `not_assessed` (FR-E-06).
   The second trigger catches the other direction: deleting the last verified
   evidence row from a score that still claims a verdict.
2. audit_log and review_decisions are append-only (FR-F-05). The code has no
   path that updates them; this makes that true of every future path too.
   The one allowed UPDATE is the FK's own ON DELETE SET NULL on actor_user_id.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION assert_score_has_evidence() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            target uuid;
            target_verdict criterion_verdict;
        BEGIN
            IF TG_TABLE_NAME = 'criterion_scores' THEN
                target := NEW.id;
            ELSE
                target := OLD.criterion_score_id;
            END IF;
            SELECT verdict INTO target_verdict FROM criterion_scores WHERE id = target;
            IF target_verdict IS NULL OR target_verdict = 'not_assessed' THEN
                RETURN NULL;  -- score gone (cascade) or exempt
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM evidence
                WHERE criterion_score_id = target AND verification <> 'unverified'
            ) THEN
                RAISE EXCEPTION 'criterion_score % has verdict % but no verified evidence',
                    target, target_verdict USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_score_requires_evidence
        AFTER INSERT OR UPDATE ON criterion_scores
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION assert_score_has_evidence()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_evidence_removal_keeps_support
        AFTER DELETE OR UPDATE ON evidence
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION assert_score_has_evidence()
        """
    )
    op.execute(
        """
        CREATE FUNCTION forbid_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE'
               AND TG_TABLE_NAME = 'audit_log'
               AND NEW.actor_user_id IS NULL
               AND (to_jsonb(NEW) - 'actor_user_id') = (to_jsonb(OLD) - 'actor_user_id') THEN
                RETURN NEW;  -- ON DELETE SET NULL of the actor, nothing else
            END IF;
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END $$;
        """
    )
    for table in ("audit_log", "review_decisions"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    for table in ("audit_log", "review_decisions"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation()")
    op.execute("DROP TRIGGER IF EXISTS trg_evidence_removal_keeps_support ON evidence")
    op.execute("DROP TRIGGER IF EXISTS trg_score_requires_evidence ON criterion_scores")
    op.execute("DROP FUNCTION IF EXISTS assert_score_has_evidence()")
