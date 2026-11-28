# Database ERD

Phase 2 deliverable: tables, relationships, constraints and indexing boundaries.

**The source of truth is [schema.dbml](schema.dbml), not this file.** Columns,
types, defaults and foreign keys are defined there once. Paste it into
[dbdiagram.io](https://dbdiagram.io) for a laid-out diagram, or compile it:

```sh
dbml2sql schema.dbml --postgres     # PostgreSQL DDL, 18 tables and 25 enum types
```

This document holds what DBML cannot express and what a diagram cannot argue:
the partial unique indexes, the CHECK constraints, the index-to-query mapping,
and the reasoning behind each. The Mermaid blocks below are generated from
`schema.dbml` by [tools/export-erd.py](tools/export-erd.py) and show
*relationships only* — column lists are not repeated here, because maintaining
18 tables of field definitions in two files is precisely how the two stop
agreeing.

**Settled before drawing** (the three forks that change the whole schema):

| Fork | Decision | Why |
| --- | --- | --- |
| People | One `users` table with a `role` enum | One auth path, one email uniqueness rule. Candidate/recruiter separation is enforced by *separate API modules and response schemas* ([code-layout.md](../code-layout.md) rule 4), not by splitting the table. |
| Primary keys | `uuid` everywhere, `gen_random_uuid()` | Application and candidate ids appear in URLs. Sequential ids make the pipeline enumerable, which is indefensible on a product whose grading criterion is access separation. |
| Tenancy | Single pool, no `organizations` | Out of scope for the brief. Adding `org_id` later is a migration plus a repository filter, not a redesign. |

**Not modelled here:** LangGraph's own checkpoint tables (`checkpoints`,
`checkpoint_writes`, `checkpoint_blobs`). They are created and owned by
`langgraph-checkpoint-postgres`, live in the same database, and are reached by
`thread_id`. Our tables store that `thread_id`; they never duplicate graph
state. Hand-modelling them would mean two sources of truth for conversation
history, and the one we wrote would be the stale one.

## Reading order

Four views instead of one 18-table diagram, because a diagram nobody can read
is not a deliverable:

1. [Identity, jobs and rubrics](#view-1--identity-jobs-and-rubrics) — what a recruiter sets up.
2. [Documents and retrieval](#view-2--documents-and-retrieval) — the RAG corpus.
3. [Application, interview, grading](#view-3--application-interview-and-grading) — the hot path.
4. [Decisions and audit](#view-4--decisions-audit-and-assistant) — the human gate.

Then [field tables](#field-reference) with exact types, then
[constraints](#constraints-that-carry-product-requirements) and
[indexes](#indexes).

---

## View 1 — identity, jobs and rubrics

<!-- BEGIN GENERATED: identity_jobs_rubrics -->

```mermaid
erDiagram
    users ||--|{ jobs : "created_by"
    jobs ||--|{ rubrics : "job_id, cascade"
    users ||--|{ rubrics : "created_by"
    rubrics ||--|{ rubric_criteria : "rubric_id, cascade"
    jobs ||--o{ documents : "job_id"
    users ||--|{ documents : "uploaded_by"
    jobs ||--|{ applications : "job_id"
    users ||--|{ applications : "candidate_user_id"
    users ||--|{ interview_invites : "created_by"
    rubrics ||--|{ interview_sessions : "rubric_id"
    rubric_criteria ||--o{ interview_turns : "criterion_id"
    rubrics ||--|{ grading_runs : "rubric_id"
    rubric_criteria ||--|{ criterion_scores : "criterion_id"
    users ||--|{ review_decisions : "reviewer_user_id"
    users ||--o{ audit_log : "actor_user_id"
    users ||--|{ assistant_conversations : "recruiter_user_id"
    jobs ||--o{ assistant_conversations : "job_id"
```

<!-- END GENERATED: identity_jobs_rubrics -->

**Why rubrics are versioned instead of edited in place.** The brief requires
reproducible scoring. If a recruiter edits a criterion after three candidates
were interviewed, those three scorecards silently describe a rubric that no
longer exists, and the comparison dashboard compares different things. So a
rubric is immutable once an interview has referenced it: editing an active
rubric creates `version + 1`, and `interview_sessions.rubric_id` pins the
version that candidate was actually graded against.

---

## View 2 — documents and retrieval

<!-- BEGIN GENERATED: documents_retrieval -->

```mermaid
erDiagram
    jobs ||--o{ documents : "job_id"
    users ||--|{ documents : "uploaded_by"
    documents ||--|{ document_chunks : "document_id, cascade"
    documents ||--o{ applications : "resume_document_id"
    document_chunks ||--o{ evidence : "document_chunk_id"
```

<!-- END GENERATED: documents_retrieval -->

**`trust_level` is a column, not a convention.** A resume is candidate-supplied
text that later reaches an LLM prompt, which is exactly the prompt-injection
surface the brief calls out. Carrying trust as data means the retrieval layer
can refuse to let an `untrusted` chunk enter a *system* prompt position, and the
sanitation step has somewhere to record what it removed. A naming convention in
the code cannot be queried, tested or audited.

**Why `embedding` is nullable and `embedding_version` exists.** Chunking is
local and deterministic; embedding is a network call to the gateway's BGE-M3
(`zehn-embed`, 1024 dimensions,
[ADR-0013](../decisions/0013-hosted-embeddings-and-reranking.md)) that can fail
or wait for a slot. Splitting them lets ingestion commit chunks and enqueue
embedding separately, survives a gateway outage without losing the upload, and
lets a model change re-embed by version instead of by re-uploading the corpus.
`embedding_model` is stored as `provider:model`, because the vendor can change
the model behind a stable name; the drift canary in ADR-0013 is a committed
fixture rather than a table, and a tripped canary bumps `embedding_version`.
See [constraints.md](../constraints.md) on why the embedding model must be
multilingual from day one — this column is what makes a wrong choice
recoverable rather than fatal.

---

## View 3 — application, interview and grading

The hot path, and where every hard requirement lands.

<!-- BEGIN GENERATED: interview_grading -->

```mermaid
erDiagram
    jobs ||--|{ applications : "job_id"
    users ||--|{ applications : "candidate_user_id"
    documents ||--o{ applications : "resume_document_id"
    applications ||--|{ interview_invites : "application_id, cascade"
    users ||--|{ interview_invites : "created_by"
    applications ||--|{ interview_sessions : "application_id"
    rubrics ||--|{ interview_sessions : "rubric_id"
    interview_sessions ||--|{ interview_turns : "session_id, cascade"
    rubric_criteria ||--o{ interview_turns : "criterion_id"
    interview_sessions ||--|{ grading_runs : "session_id"
    rubrics ||--|{ grading_runs : "rubric_id"
    grading_runs ||--|{ criterion_scores : "grading_run_id, cascade"
    rubric_criteria ||--|{ criterion_scores : "criterion_id"
    grading_runs ||--|{ run_highlights : "grading_run_id, cascade"
    criterion_scores ||--|{ run_highlights : "criterion_score_id, cascade"
    criterion_scores ||--|{ evidence : "criterion_score_id, cascade"
    interview_turns ||--o{ evidence : "turn_id"
    document_chunks ||--o{ evidence : "document_chunk_id"
    applications ||--|{ review_decisions : "application_id"
    grading_runs ||--o{ review_decisions : "grading_run_id"
```

<!-- END GENERATED: interview_grading -->

### What three columns here actually buy

**`interview_sessions.thread_id` + the partial unique index.** This is the whole
disconnect/resume answer. The WebSocket holds nothing; conversation state lives
in the LangGraph checkpoint addressed by `thread_id`. A browser refresh creates
a new socket that resolves the same `thread_id` and resumes at the same
question. And because a partial unique index allows only one row per application
in `(pending, active, disconnected)`, a double-clicked invite link cannot start
a second session — the second insert fails in the database, not in a
check-then-insert race in Python.

**`grading_runs.idempotency_key` + `prompt_version` + `temperature`/`seed`.**
"Idempotent scoring retries" and "grading consistency across repeated runs" are
both graded. The key is derived, not random: the same session, rubric,
transcript and prompt version produce the same key, so a retried worker job
collides instead of double-writing a second scorecard. Recording the model,
prompt version, temperature and seed is what makes a reported consistency number
mean something — without them the measurement has no independent variable.

**`evidence.verification`.** A score with no evidence row is invalid, enforced
below. But evidence that *claims* a quote is not enough either: the grading graph
re-locates each quote in the stored transcript and records whether it matched
exactly, matched fuzzily, or did not match. An `unverified` quote is a
hallucinated one, and the scorecard must be able to say so instead of displaying
it as fact.

Two details make that matching honest on this gateway
([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
Both sides go through `domain/text/normalize.py` first, because the STT writes
Uzbek `ʻ` as ASCII `'` while the model mixes both forms, and an unnormalized
match would mark a real quote `unverified`. And `evidence.start_ms`/`end_ms`
come from `interview_turns.words`, the per-word timings the gateway returns on
every chunk, so a clickable quote lands on the sentence rather than the start
of the turn (`FR-G-03`).

---

## View 4 — decisions, audit and assistant

<!-- BEGIN GENERATED: decisions_audit -->

```mermaid
erDiagram
    applications ||--|{ review_decisions : "application_id"
    grading_runs ||--o{ review_decisions : "grading_run_id"
    users ||--|{ review_decisions : "reviewer_user_id"
    users ||--o{ audit_log : "actor_user_id"
    users ||--|{ assistant_conversations : "recruiter_user_id"
    jobs ||--o{ assistant_conversations : "job_id"
    assistant_conversations ||--|{ assistant_messages : "conversation_id, cascade"
```

<!-- END GENERATED: decisions_audit -->

`review_decisions` is append-only: no `updated_at`, no deletes. A recruiter
changing their mind inserts a second row. The application's current stage lives
on `applications.stage`; this table is the history of *who decided what and
why*, which is the audit log the brief asks for at the decision gate
specifically.

---

## Field reference

The 25 Postgres enum types are defined in [schema.dbml](schema.dbml) — real
types, not `text` with a check and not Python-side validation, so an invalid
value is rejected by the database rather than by whichever code path happened
to remember to look.

Conventions applied to every table:

- `id uuid PRIMARY KEY DEFAULT gen_random_uuid()` (pgcrypto / PG 13+ built-in).
- `created_at timestamptz NOT NULL DEFAULT now()`; `updated_at` only on tables
  that are actually mutated (not on `interview_turns`, `evidence`,
  `review_decisions`, `audit_log`).
- All timestamps `timestamptz`. Never `timestamp`.
- Audio positions are **integer milliseconds from session start**, never wall
  clock. A quote has to stay clickable after the recording is re-encoded.
- Money-free schema, so `numeric(5,4)` for 0..1 scores and `numeric(6,2)` for
  weighted totals; no floats for anything a recruiter reads.

## Constraints that carry product requirements

Each one exists because a brief requirement would otherwise be a promise in
prose. Written as the constraint, then the requirement it discharges.

**No duplicate interview sessions**
```
CREATE UNIQUE INDEX ux_sessions_one_live_per_application
  ON interview_sessions (application_id)
  WHERE status IN ('pending', 'active', 'disconnected');
```

**No duplicate grading jobs**
```
CREATE UNIQUE INDEX ux_grading_one_inflight_per_session
  ON grading_runs (session_id)
  WHERE status IN ('queued', 'running');

ALTER TABLE grading_runs ADD CONSTRAINT uq_grading_idempotency
  UNIQUE (idempotency_key);
```

**One active rubric per job**
```
CREATE UNIQUE INDEX ux_rubrics_one_active_per_job
  ON rubrics (job_id) WHERE status = 'active';
ALTER TABLE rubrics ADD CONSTRAINT uq_rubric_version UNIQUE (job_id, version);
```

**One application per candidate per job**
```
ALTER TABLE applications ADD CONSTRAINT uq_application UNIQUE (job_id, candidate_user_id);
```

**Idempotent document ingestion** — re-uploading the same bytes for the same job
is a no-op, not a second copy of the corpus.
```
CREATE UNIQUE INDEX ux_documents_checksum
  ON documents (kind, coalesce(job_id, '00000000-0000-0000-0000-000000000000'::uuid), checksum_sha256);
```

**Evidence shape matches its source** — a transcript quote must carry a turn and
a timestamp; a document quote must carry a chunk.
```
ALTER TABLE evidence ADD CONSTRAINT ck_evidence_target CHECK (
  (source = 'transcript'
     AND turn_id IS NOT NULL AND start_ms IS NOT NULL AND end_ms IS NOT NULL
     AND document_chunk_id IS NULL)
  OR
  (source IN ('resume', 'reference_doc')
     AND document_chunk_id IS NOT NULL AND turn_id IS NULL)
);
```

**A score cannot exist without evidence.** This one cannot be a column check —
it is a cardinality rule across two tables. Enforced at the end of the grading
transaction, so a partially written scorecard never becomes visible:
```
ALTER TABLE criterion_scores ADD CONSTRAINT ck_score_assessed CHECK (
  (verdict = 'not_assessed' AND score IS NULL)
  OR (verdict <> 'not_assessed' AND score IS NOT NULL)
);
-- plus, inside the grading transaction, a DEFERRABLE trigger (or an explicit
-- assertion before COMMIT): every criterion_scores row with verdict <> 'not_assessed'
-- has >= 1 evidence row. 'not_assessed' is the honest escape hatch: the topic
-- never came up, so there is nothing to quote.
```

**Consent before capture** — `FR-C-07`. No audio frame may be accepted before
the candidate has agreed to being recorded, and the agreement is a row, not a
log line.
```
ALTER TABLE interview_sessions ADD CONSTRAINT ck_consent_before_capture CHECK (
  status = 'pending' OR consent_at IS NOT NULL
);
```
A session may exist in `pending` while the device check runs. The moment it
becomes `active` the consent timestamp has to be there, so a recorded interview
with no consent record cannot be represented at all.

**The score is a function of the verdict** — `FR-E-07`. The model emits a
verdict and never a number; the number is derived, so the two cannot disagree.
```
ALTER TABLE criterion_scores ADD CONSTRAINT ck_score_from_verdict CHECK (
  (verdict = 'met'           AND score = max_score)
  OR (verdict = 'partially_met' AND score = round(max_score / 2.0, 2))
  OR (verdict = 'not_met'       AND score = 0)
  OR (verdict = 'not_assessed'  AND score IS NULL)
);
```
This replaces the weaker range check. The mapping lives in `domain/rubric/scoring.py`
as the single source and is asserted here as the last line of defence — given a
fixed set of verdicts the totals are identical every time, with no model call,
which is exactly what `FR-E-07` asks to be able to demonstrate.

The overall score renormalizes over assessed criteria only:
`sum(weight * score / max_score) / sum(weight)` across rows where
`verdict <> 'not_assessed'`. A criterion that never came up must not be scored
as a zero — that would punish a candidate for the interviewer running out of
turns.

**Spend ceiling** — `NFR-19`. Counters exist on both `interview_sessions` and
`grading_runs` so the ceiling is checked before the next provider call, not
discovered afterwards. The session counts all three billing units the gateway
uses ([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)):
LLM tokens, `stt_billed_seconds` (summed from the gateway's `usage.seconds`,
which rounds every chunk up to a whole second, so audio length would
under-count) and `tts_characters` (counted by us, since TTS reports no usage).
`provider_cost_usd` prices them from configuration; the prices themselves are
`Q-16`. Not a CHECK: the limit is configuration, and the enforcement point is
the graph node that decides whether to ask another question. The columns are
what make the limit auditable — and a ceiling that counted only the LLM would
not satisfy the requirement.

**Budgets and weights**
```
ALTER TABLE jobs ADD CONSTRAINT ck_turn_budget CHECK (max_turns BETWEEN 1 AND 60);
ALTER TABLE jobs ADD CONSTRAINT ck_time_budget CHECK (max_duration_sec BETWEEN 60 AND 5400);
ALTER TABLE rubric_criteria ADD CONSTRAINT ck_weight CHECK (weight > 0 AND weight <= 1);
ALTER TABLE criterion_scores ADD CONSTRAINT ck_score_range CHECK (score IS NULL OR (score >= 0 AND score <= max_score));
ALTER TABLE interview_turns ADD CONSTRAINT ck_turn_span CHECK (ended_ms IS NULL OR ended_ms >= started_ms);
```
Weights summing to 1 per rubric is a service-layer invariant checked on rubric
activation, not a database constraint — a per-row check cannot see the set, and
a trigger over the whole rubric would fire on every criterion insert during
authoring.

**Checked in the same place** (`FR-B-07`): `jobs.max_turns` must be at least the
number of `required_skill` plus `must_check_topic` criteria in the active
rubric. A job whose budget cannot cover its own criteria produces interviews
that are guaranteed to leave criteria `not_assessed`, so publishing is rejected
naming the shortfall. Like the weights rule it spans rows that no per-row CHECK
can see, and it belongs next to the weights check rather than in a second place
that will be forgotten.

**Monotonic turn order**
```
ALTER TABLE interview_turns ADD CONSTRAINT uq_turn_index UNIQUE (session_id, turn_index);
```

**Invite tokens** — the raw token is returned once at creation and never stored;
only `token_hash` persists. Lookup is by hash, so a database dump does not hand
over working interview links.

## Deletion and the tombstone

`EC-R-05`: a recruiter deletes a candidate's data on request. Deletion is a
procedure, not a cascade, because the order matters and because one table is
deliberately exempt.

**Order.** Objects first, rows second, tombstone last.

1. **Object storage.** Per-turn audio segments, the mixed session recording,
   and the CV object. Deleting rows first would destroy the only pointers to
   these objects and leave them orphaned in MinIO — unreachable, undeletable
   and still personal data.
2. **Postgres, leaf to root.** `evidence` → `run_highlights` →
   `criterion_scores` → `grading_runs` → `interview_turns` →
   `interview_sessions` → `interview_invites` → `review_decisions` →
   `document_chunks` → `documents` → `applications`. Most of these are already
   `ON DELETE CASCADE`, so in practice deleting `applications` and the
   candidate's `documents` does the work; the order is written out because a
   partial failure must be resumable, and the operator needs to know where it
   stopped.
3. **The LangGraph checkpoint.** Addressed by `thread_id`, in tables we do not
   own. Conversation state lives there, so a deletion that skips it has not
   deleted the interview. This is the step most likely to be forgotten,
   precisely because the tables are not in this document.
4. **The user row,** if the candidate exists only as a candidate. Recruiters
   and hiring managers are never deleted this way.
5. **Tombstone.**

**The tombstone** is one `audit_log` row written in the same transaction as
step 2, naming no personal data:

```
action       = 'candidate.data_erased'
entity_type  = 'application'
entity_id    = <the deleted application id>
actor_user_id= <recruiter who executed it>
payload      = {"job_id": ..., "requested_at": ..., "objects_deleted": 14,
                "sessions": 1, "grading_runs": 2, "checkpoint_purged": true}
```

No name, no email, no quote, no transcript fragment. The row proves that a
deletion happened and that it was complete, which is what an auditor needs,
without reintroducing the data it removed.

**Why `audit_log` survives.** It is the one table deletion does not empty.
Every other row referencing the candidate is gone; the audit entries keep only
an id that now points at nothing, and `audit_log.actor_user_id` is
`ON DELETE SET NULL` so the log outlives the person it describes. Entries
written before the deletion are retained for their non-personal content — which
action, when — and any payload that contained personal data is overwritten with
`{"redacted": true}` during step 2 rather than left intact.

**The conflict, stated plainly.** `review_decisions.reason` is free text a
recruiter wrote about a specific person, so it is personal data and it goes.
That also destroys the record of *why* this candidate was rejected, which
[domain-study.md](../../requirements/domain-study.md) §1 lists as a requirement
of its own. Both cannot hold. The resolution is that erasure wins when the
candidate requests it, and the tombstone records that decisions existed and how
many — not what they said. A reviewer should be told this rather than shown a
schema that pretends the tension is absent.

**Not implemented yet.** This is a specification, not a built path: `EC-R-05`
is marked for a later slice. It is written here because the schema has to be
able to express it, and because a deletion path retrofitted after there is
production data is the expensive kind.

## Indexes

Beyond the unique indexes above, driven by the actual query list rather than by
guessing:

| Index | Query it serves |
| --- | --- |
| `applications (job_id, stage, created_at DESC)` | Recruiter pipeline board per job |
| `applications (candidate_user_id)` | Candidate's own applications (authorization check) |
| `interview_sessions (application_id, started_at DESC)` | Session history, resume lookup |
| `interview_sessions (status, last_activity_at)` | Reaper job: `active` sessions with no activity → `abandoned` |
| `interview_turns (session_id, turn_index)` | Transcript render (covered by the unique index) |
| `interview_turns (session_id, started_ms)` | Transcript↔audio sync during playback |
| `grading_runs (session_id, started_at DESC)` | Latest scorecard |
| `grading_runs (status) WHERE status IN ('queued','running')` | Worker pickup, stuck-job detection |
| `criterion_scores (grading_run_id)` | Scorecard assembly |
| `criterion_scores (grading_run_id) WHERE needs_review` | Borderline queue for the human gate |
| `evidence (criterion_score_id)` | Evidence per score |
| `evidence (turn_id)` | "What else was cited from this turn" |
| `document_chunks USING hnsw (embedding vector_cosine_ops)` | Vector half of hybrid search |
| `document_chunks USING gin (content_tsv)` | Keyword half of hybrid search |
| `document_chunks (document_id, chunk_index)` | Re-chunk / re-embed by document (unique) |
| `documents (job_id, kind, status)` | "Is this job's corpus indexed yet?" |
| `interview_turns USING gin (flags)` | "Which interviews were degraded, and how" — the review-time quality filter |
| `run_highlights (grading_run_id, kind, order_index)` | Scorecard strengths and gaps, in order |
| `run_highlights (criterion_score_id)` | Which bullet points cite a disputed score |
| `audit_log (entity_type, entity_id, created_at DESC)` | Audit trail for one entity |
| `review_decisions (application_id, created_at DESC)` | Decision history on a candidate |

Two notes on the vector index. HNSW rather than IVFFlat: IVFFlat needs a
populated table to build a useful list count, and the corpus here starts empty
and grows per job. And the vector index is **not partitioned per job** — filtered
search (`WHERE document_id IN (...)` for the job's corpus) runs as a post-filter
over the HNSW scan, which is fine at this corpus size and avoids the recall
collapse that pre-filtering an ANN index causes. Worth re-measuring in S5 and
recording the number.

## Open questions for the next pass

1. **Per-turn audio objects vs. one session file.** The schema has both
   (`interview_turns.audio_object_key` and `interview_sessions.recording_object_key`),
   because [constraints.md](../constraints.md) rules out diarization by storing
   labelled segments and mixing only for playback. The open part is whether per-turn
   objects are deleted after the mixed recording is finalized, or kept as the
   source of truth. Keeping them costs storage; deleting them makes a failed mix
   unrecoverable. Leaning toward keeping them until `recording_status = 'ready'`
   and then a retention policy.
2. **`cv_profile` as `jsonb` vs. real tables** (`candidate_skills`,
   `candidate_roles`). `jsonb` now, because nothing queries across candidate
   skills yet — the comparison dashboard queries *scores*, not parsed CV fields.
   If "filter candidates by skill" becomes a feature, that is the moment to
   normalize.
3. ~~SQLModel vs. SQLAlchemy + separate Pydantic schemas~~ — **settled** in
   [ADR-0001](../decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md):
   SQLAlchemy models in `db/models/`, separate Pydantic schemas per audience, and
   a handler never returns a table class. The constraints in this ERD are the
   last line of defence, not the only one — request schemas reject bad input at
   the edge with a 422 before any of these CHECKs fire.
