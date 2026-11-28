# AI Hiring Platform

Project ID: AI-APP-03 — internship project (3 weeks).

Full-stack AI web app for first-round hiring screens: recruiters publish job
openings with rubrics and reference docs, candidates apply with a CV and take a
live spoken AI interview in the browser, recruiters review audio playback, a
synced transcript and a quote-verified scorecard.

## Status

**Design, pending approval.** No application code yet, by instruction:
implementation starts once the requirements and the design pack are approved.

Hosted API keys were confirmed on **2026-11-27**, so speech no longer runs on
this host
([ADR-0011](docs/architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
The provider was named and measured the same day: one gateway, **Zehnmind**,
serves every AI call — LLM, STT, TTS, embeddings and reranking — behind one key.
It has no streaming STT or TTS, so the voice path is pause-chunked STT and
sentence-level TTS ([ADR-0012](docs/architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)), and the retrieval models are hosted too ([ADR-0013](docs/architecture/decisions/0013-hosted-embeddings-and-reranking.md)).
Uzbek is the primary demo language. What the provider has not stated yet —
rate limit, pricing, context window, data terms — is tracked as `Q-16` and
`Q-08` in [docs/requirements/open-questions.md](docs/requirements/open-questions.md).

- Phase 1 — requirements & problem discovery: [docs/requirements](docs/requirements/)
- Phase 2 — architecture & design pack: [docs/architecture](docs/architecture/)

Measurement is no longer waiting on anything outside the project: the voice
latency spike ([docs/architecture/spike-voice-latency.md](docs/architecture/spike-voice-latency.md))
is unblocked by the key, and the retrieval numbers — Recall@k across chunking
variants, with and without reranking — need only the eval corpus. Both are
tracked in
[docs/requirements/open-questions.md](docs/requirements/open-questions.md) §4.

## Provider key

Every AI call goes to the Zehnmind gateway with one project key, read from the
environment as `ZEHN_API_KEY`. It is never committed, never written into
`.env.example` with a value, and never reaches the frontend: only the API and
the worker read it. The provider's guide is
[docs/aiaas-guide.html](docs/aiaas-guide.html). The test suite needs no key; it
runs against fakes (`FR-H-04`).

## Stack

| Layer | Choice |
| --- | --- |
| API & realtime | FastAPI + WebSockets, Pydantic v2 |
| Data | PostgreSQL 17, SQLAlchemy 2.x async, Alembic |
| Retrieval | pgvector (HNSW) + Postgres full-text, fused by RRF, reranked by `zehn-rerank` (Qwen3-Reranker-4B, hosted) |
| Embeddings | `zehn-embed` (BGE-M3, 1024 dim, hosted) |
| Object storage | MinIO (session audio, CVs, reference docs) |
| Jobs & broker | ARQ on Redis |
| Orchestration | LangGraph with the Postgres checkpointer |
| LLM, STT, TTS | Zehnmind gateway behind per-capability adapters: `glm-5.3-flash`, `zehn-whisper` (pause-chunked upload), `omnivoice` (sentence-level, Uzbek voices) |
| Models on this host | Silero VAD only (ONNX, in the API) — barge-in and chunk boundaries |
| Processes | API + WS, worker, migrations, frontend — four, none of them a speech server |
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
  corrections Phase 1 turned up, and the voice latency spike, which the provider
  key now unblocks.
- **Approval** — slice S1 onwards from
  [docs/architecture/workflow.md](docs/architecture/workflow.md): Compose
  skeleton, auth/RBAC, jobs + rubrics, CV ingestion, hybrid retrieval.
- **Then** — interview state machine in text mode, grading pipeline with quote
  verification, recruiter portal.
- **Then** — real voice room (barge-in, disconnect/resume, full recording), test
  suite, evaluation report, README walkthrough and demo.

Calendar dates for the implementation phases depend on the review date and the
final deadline (`Q-15`).
