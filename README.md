# AI Hiring Platform

Project ID: AI-APP-03 — internship project (3 weeks).

Full-stack AI web app for first-round hiring screens: recruiters publish job
openings with rubrics and reference docs, candidates apply with a CV and take a
live spoken AI interview in the browser, recruiters review audio playback, a
synced transcript and a quote-verified scorecard.

## Status

Phase 2 (architecture & design). No application code yet — diagrams and
trade-off rationale come before implementation. See
[docs/architecture](docs/architecture/).

## Planned stack

| Layer | Choice |
| --- | --- |
| API & realtime | FastAPI + WebSockets |
| Data | PostgreSQL + pgvector, Alembic, SQLAlchemy 2.x |
| Object storage | MinIO (session audio, CVs, reference docs) |
| Jobs & broker | TBD (ARQ or Celery) + Redis |
| Orchestration | LangGraph (live interview graph + grading graph) |
| Speech | Silero VAD, faster-whisper (STT), Piper/Kokoro (TTS) |
| Retrieval | Hybrid vector + keyword, reranked |
| Frontend | React + Vite + TypeScript, Tailwind, shadcn/ui |
| Infra | Docker Compose, Nginx |

Final picks are justified in the design pack.

## Repo layout (target)

```
docs/architecture/   C4, sequence, ERD and LangGraph diagrams + rationale
docs/brief.md        Original project brief
backend/             FastAPI app, workers, LangGraph graphs
frontend/            Recruiter portal + candidate interview room
eval/                Evaluation dataset and reports
```

## Milestones

- **Week 1** — design pack, Compose skeleton, auth/RBAC, jobs + rubrics, CV
  ingestion, hybrid retrieval. Throwaway spike of the voice loop to measure
  turn latency early.
- **Week 2** — interview state machine in text mode, grading pipeline with
  quote verification, recruiter portal.
- **Week 3** — real voice room (barge-in, disconnect/resume, full recording),
  test suite, evaluation report, README walkthrough and demo.
