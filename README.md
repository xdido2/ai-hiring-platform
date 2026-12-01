# AI Hiring Platform

Project ID: AI-APP-03 — internship project.

Full-stack AI web app for first-round hiring screens: recruiters publish job
openings with rubrics and reference docs, candidates apply with a CV and take a
live spoken AI interview in the browser, recruiters review audio playback, a
synced transcript and a quote-verified scorecard, then make the decision.

## Status

**Phase 3 delivered, scope cut to the critical path.** Everything the brief's
demo needs works end to end. These features were left out on purpose to meet
the deadline:

| Cut | Why it is safe to leave out |
| --- | --- |
| Voice mode of the recruiter assistant | The chat assistant answers the same grounded questions; voice is transport over it |
| Live TTS voice catalogue endpoint | The job form offers omnivoice's 22 built-in voices as a fixed list, each with a play button |
| Side-by-side candidate comparison | The pipeline already ranks by score; the scorecard shows every criterion with evidence |
| Evaluation and voice-simulation CLI | The numbers it measured are kept in [eval/report.md](eval/report.md) |
| Embedding drift canary, Prometheus `/metrics` | Operational extras, not part of the product flow |
| Per-interview spend ceiling | The cost counters still run per session; prices are unknown (`Q-16`) |

- Phase 1 — requirements & problem discovery: [docs/requirements](docs/requirements/)
- Phase 2 — architecture & design pack: [docs/architecture](docs/architecture/)
- Phase 3 — the code in [backend/](backend/) and [frontend/](frontend/), measurements in [eval/](eval/)

## Run it

You need Docker with Compose, plus `uv` and Node 24 for the host-side checks.
Every AI call goes to the Zehnmind gateway with one project key, read from the
shell environment as `ZEHN_API_KEY`. The key is never committed and never
reaches the frontend.

```bash
cd backend
docker compose up -d --build                 # real providers: needs ZEHN_API_KEY in the shell
# or, with no key and no spend:
docker compose -f docker-compose.yml -f docker-compose.fake.yml up -d --build

# staff accounts (there is no staff sign-up endpoint by design)
docker compose exec api python -m app.cli seed --email recruiter@demo.uz --password <password>
docker compose exec api python -m app.cli seed --email manager@demo.uz --password <password> --role hiring_manager
```

Open http://localhost:58080. API docs: http://localhost:58000/docs.
Invitation emails are caught by Mailpit: http://localhost:58025 (set `SMTP_*` for a real relay).
Readiness of every dependency: http://localhost:58080/health/ready.

Optional demo data, through the public API (refuses to run on real providers):

```bash
cd frontend && npm ci
npm run seed:demo -- --api http://localhost:58000 --email recruiter@demo.uz --password <password>
```

## Demo walkthrough

1. **Job and rubric.** Sign in as the recruiter, create a job, add rubric
   criteria (required skills, must-check topics, red flags) with weights,
   activate the rubric, upload the job spec and reference docs, publish.
2. **Candidate.** Apply with a CV on the public job page (or bulk import);
   issue an invite on the application page. The candidate gets it by email
   (open it in Mailpit); the recruiter also sees the link once. In the lobby
   the candidate picks the interview language (uz, ru, en) and voice or text.
3. **Voice interview.** Device check, consent, then the room. Answer out loud;
   interrupt the interviewer mid-sentence to see barge-in. **Refresh the page
   mid-interview**: it rejoins at the same question.
4. **Scorecard.** After the interview the worker grades every criterion. Open
   the application: every verdict links to the exact quote, and clicking it
   plays the recording from that moment. Override a verdict with a reason and
   make the decision; both land in the audit log.
5. **Assistant.** Ask across candidates, e.g. "Who has real experience with
   database migrations, and what did they say?". Every claim links to its
   source.

## Tests

No paid calls: the suites run on deterministic fake providers.

```bash
cd backend
docker compose up -d postgres redis minio
cp .env.example .env && uv sync
uv run pytest                     # 149 tests: unit, integration (real Postgres/Redis), e2e (WebSocket + ARQ worker)
uv run ruff check src tests && uv run mypy

cd ../frontend
npm run typecheck && npm run lint && npm test      # unit
npm run e2e                                        # Playwright against the fake-provider stack
```

## Stack

| Layer | Choice |
| --- | --- |
| API & realtime | FastAPI + WebSockets, Pydantic v2 |
| Data | PostgreSQL 17, SQLAlchemy 2.x async (psycopg3), Alembic |
| Retrieval | pgvector (HNSW) + Postgres full-text, fused by RRF, reranked by `zehn-rerank` |
| Embeddings | `zehn-embed` (BGE-M3, 1024 dim, hosted) |
| Object storage | MinIO (session audio, CVs, reference docs) |
| Jobs & broker | ARQ on Redis |
| Orchestration | LangGraph with the Postgres checkpointer |
| LLM, STT, TTS | Zehnmind gateway behind per-capability adapters: `glm-5.3-flash`, `zehn-whisper` (pause-chunked upload), `omnivoice` (sentence-level, Uzbek voices) |
| Models on this host | Silero VAD only (ONNX, in the API): barge-in and chunk boundaries |
| Frontend | React + Vite + TypeScript, Tailwind, Radix, TanStack Query |
| Infra | Docker Compose, Nginx |

Every pick, what it was chosen over, and what is deliberately unused:
[docs/architecture/stack.md](docs/architecture/stack.md). The decisions are in
[docs/architecture/decisions/](docs/architecture/decisions/).

## Measurements

From [eval/report.md](eval/report.md), live on the gateway:

- Retrieval, 20 queries: Recall@1 95% hybrid, 100% with reranking (+170 ms per query).
- Voice, 4 Uzbek turns: time to the first content sentence p50 2.9 s / p95 3.4 s,
  so `NFR-01` (p50 ≤ 1.5 s) is not met yet. The main cost is a separate,
  non-streamed answer-assessment LLM call in front of the next question; merging
  it into the question stream is the next fix.
- Prompt injection in a CV moved 0 verdicts.

## Repo layout

```
docs/requirements/   Requirements, edge cases, fairness risks, security boundaries
docs/architecture/   C4, sequence, ERD and LangGraph diagrams + ADRs + rationale
docs/brief.md        Original project brief
backend/             FastAPI API + interview WebSocket, ARQ worker, LangGraph graphs, migrations
frontend/            Recruiter portal + candidate interview room
eval/                Evaluation dataset, raw results and the report
```
