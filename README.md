# AI Hiring Platform

Project ID: AI-APP-03 — internship project (3 weeks).

Full-stack AI web app for first-round hiring screens: recruiters publish job
openings with rubrics and reference docs, candidates apply with a CV and take a
live spoken AI interview in the browser, recruiters review audio playback, a
synced transcript and a quote-verified scorecard.

## Status

**Design, pending approval.** No application code yet, by instruction:
implementation starts once the requirements and the design pack are approved and
provider API keys are issued.

- Phase 1 — requirements & problem discovery: [docs/requirements](docs/requirements/)
- Phase 2 — architecture & design pack: [docs/architecture](docs/architecture/)

Measurement is the one thing that is not waiting: the local stages of the voice
latency spike need no keys, and the decisions they gate are listed in
[docs/requirements/open-questions.md](docs/requirements/open-questions.md) §4.

## Stack

| Layer | Choice |
| --- | --- |
| API & realtime | FastAPI + WebSockets, Pydantic v2 |
| Data | PostgreSQL 17, SQLAlchemy 2.x async, Alembic |
| Retrieval | pgvector (HNSW) + Postgres full-text, fused by RRF, reranked with FlashRank |
| Embeddings | `multilingual-e5-small` (384 dim), ONNX |
| Object storage | MinIO (session audio, CVs, reference docs) |
| Jobs & broker | ARQ on Redis |
| Orchestration | LangGraph with the Postgres checkpointer |
| LLM | Hosted API behind a provider interface (provider pending keys) |
| Speech | Silero VAD, faster-whisper (CTranslate2), Piper TTS — all local, no PyTorch |
| Frontend | React + Vite + TypeScript, Tailwind, shadcn/ui, TanStack Query |
| Infra | Docker Compose, Nginx |

Every pick, what it was chosen over, and what is deliberately unused:
[docs/architecture/stack.md](docs/architecture/stack.md).

## Repo layout (target)

```
docs/requirements/   Requirements, edge cases, fairness risks, security boundaries
docs/architecture/   C4, sequence, ERD and LangGraph diagrams + ADRs + rationale
docs/brief.md        Original project brief
backend/             FastAPI app, workers, LangGraph graphs
frontend/            Recruiter portal + candidate interview room
eval/                Evaluation dataset and reports
```

## Milestones

- **Now → design review** — requirements pack, the remaining ADRs, the design
  corrections Phase 1 turned up, and the voice latency measurement that needs no
  API keys.
- **Approval + keys** — slice S1 onwards from
  [docs/architecture/workflow.md](docs/architecture/workflow.md): Compose
  skeleton, auth/RBAC, jobs + rubrics, CV ingestion, hybrid retrieval.
- **Then** — interview state machine in text mode, grading pipeline with quote
  verification, recruiter portal.
- **Then** — real voice room (barge-in, disconnect/resume, full recording), test
  suite, evaluation report, README walkthrough and demo.

Calendar dates for the implementation phases depend on the review date and the
final deadline (`Q-15`).
