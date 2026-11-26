# Architecture decision records

One file per decision that would be expensive to reverse. Numbered, dated,
never edited after acceptance — a decision that changes gets a new ADR that
supersedes the old one, so the history of the thinking stays readable.

Written at the moment of deciding, not reconstructed afterwards. Most review
questions take the form "why not X?", and the answer is worth more when it is
dated before the code than when it is assembled after it.

Use `0000-template.md`. Keep each one to a page.

## Index

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-sqlalchemy-models-and-separate-pydantic-schemas.md) | SQLAlchemy models with separate Pydantic schemas, not SQLModel | accepted |
| [0010](0010-structurizr-dsl-and-dbml-for-diagrams.md) | Structurizr DSL for the C4 model, DBML for the schema | accepted |

Numbers are identifiers, not an order of events: 0002-0009 are reserved below
for decisions already scoped, so a decision taken ahead of them takes the next
free number instead of displacing one.

## Decisions waiting to be written

In writing order. The first group needs nothing but argument, so it is what gets
written before the design review; the rest name what they are waiting for.

**Writable now**

| # | Decision | Why it is first |
| --- | --- | --- |
| 0002 | Where interview state lives, and how it survives a disconnect or a worker restart | The single most-questioned decision in the project (`FR-D-06`, `FR-D-07`) |
| 0003 | Prompt-injection containment for candidate-supplied resumes | Layers already argued in [../../requirements/security-boundaries.md](../../requirements/security-boundaries.md) §5; needs the ADR form and the explicit list of what it does not cover |
| 0004 | How grading stays reproducible, and the verdict-not-number rule | Carries `FR-E-07`, `FR-E-09`, `FAIR-01`, `FAIR-14`, including the honest limit of a hosted LLM |
| 0005 | Idempotency keys for session start and grading jobs | Four-field key; argue why a session-only key is wrong (`EC-C-06`) |
| 0006 | Vector store: pgvector vs a dedicated vector database | Corpus size argument is in [../../requirements/domain-study.md](../../requirements/domain-study.md) §5 |
| 0007 | Job queue: ARQ vs Celery vs Taskiq | Memory budget drives it |
| 0008 | Static frontend delivery: Nginx vs FastAPI | Short; `docs_url` and the candidate-facing surface decide it |
| 0009 | Interview language support: what is promised per language | Needs the WER numbers to be final, but the framing is already decided |

**Blocked on measurement** (measurable without API keys — see
[../../requirements/open-questions.md](../../requirements/open-questions.md) §4)

- STT strategy: utterance-level (VAD-segmented) vs streaming. _Gated on the
  latency spike._
- TTS engine and streaming granularity, including whether Uzbek is spoken at all.
- Chunking strategy for CVs, job specs and reference docs. _Gated on Recall@k._

**Blocked on API keys**

- LLM provider and model: hosted API behind a provider interface — which one,
  what it costs per interview, and whether per-criterion independent scoring is
  affordable.

**Settled without an ADR**

- Remote offload: `chaqa` was measured on 2025-11-25 and rejected as hot-path
  capacity. Recorded in [../constraints.md](../constraints.md); it does not need
  its own ADR unless the decision is revisited.
