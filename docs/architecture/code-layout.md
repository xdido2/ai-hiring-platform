# Code layout & entrypoints

The target tree, the rule behind every boundary, and the processes that start
the system. Written before the code so the first file lands in the right place.

A layout is not decoration: it is where the review questions get answered.
"How do you test the interview logic without audio?" is answered by the tree
below, or it is not answered at all.

## Processes (entrypoints)

The system is five processes, not one. Each is a separate entrypoint and a
separate box in the C4 container diagram.

| Process | Entrypoint | Responsibility |
| --- | --- | --- |
| API + WebSocket | `backend/src/app/main.py` | HTTP endpoints, WS transport for the interview room. Holds no models. |
| Background worker | `backend/src/app/worker.py` | Ingestion, grading, finalizing recordings. Holds embedding + reranker models. |
| Speech process | `backend/src/app/speech_server.py` | VAD + STT + TTS inference. One process, bounded concurrency. |
| Migrations | `backend/alembic.ini` + `migrations/` | Schema versioning. Runs to completion, then exits. |
| Frontend | `frontend/src/main.tsx` | Recruiter portal + candidate room. Nginx serves the build. |

Why speech is its own process and not a module inside the worker: the models
cost 0.5-1 GB resident and seconds to load. Loading them per request is
impossible, loading them in two processes doubles the cost for nothing, and
loading them inside the API makes every deploy of a route reload Whisper. One
owner, reached over the broker. See [constraints.md](constraints.md).

## Backend tree

```
backend/
  pyproject.toml            # deps, ruff, mypy, pytest config
  alembic.ini
  migrations/versions/      # one file per schema change, reviewed like code
  src/app/
    main.py                 # ASGI app factory: routers, middleware, lifespan
    worker.py               # ARQ WorkerSettings: task list, startup/shutdown
    speech_server.py        # speech inference loop
    cli.py                  # admin: seed, reindex, run-eval
    config.py               # Settings from env. No literal host or port anywhere else.
    deps.py                 # FastAPI dependencies: session, current principal, role guards

    domain/                 # pure Python. No FastAPI, no SQLAlchemy, no network.
      interview/
        state.py            # what an interview IS: phase, covered topics, budget
        machine.py          # legal transitions, turn/time budget, when to follow up
        policy.py           # how a rubric criterion turns into the next question
      rubric/
        scoring.py          # criterion -> score, deterministic given inputs
        evidence.py         # quote + timestamp validation: a score without evidence is invalid
      documents/
        chunking.py
        sanitation.py       # strip/neutralize instructions hidden in candidate CVs

    adapters/               # every external dependency, behind one interface + a fake
      llm/        base.py  <provider>.py  fake.py
      stt/        base.py  faster_whisper.py  fake.py
      tts/        base.py  piper.py  fake.py
      vad/        base.py  silero.py
      embeddings/ base.py  local.py  fake.py
      reranker/   base.py  local.py  fake.py
      storage/    base.py  minio.py  local.py

    db/
      session.py            # engine, session factory
      models/               # SQLAlchemy models, one file per aggregate
    repositories/           # SQL per aggregate. Transaction boundaries visible here.

    services/               # use-cases: orchestrate domain + repos + adapters
      jobs.py  applications.py  ingestion.py  retrieval.py
      interview_session.py    # start/resume/end, idempotency, concurrency cap
      grading.py

    graphs/                 # LangGraph topology only
      interview/  state.py  nodes.py  graph.py
      grading/    state.py  nodes.py  graph.py
      checkpointer.py       # Postgres-backed; survives restarts

    api/
      v1/
        router.py           # mounts module routers under /api/v1
        auth.py  jobs.py  rubrics.py  candidates.py  applications.py
        interviews.py  reviews.py  assistant.py
      candidate/            # endpoints a candidate may reach, separate on purpose
        session.py
      ws/
        protocol.py         # message envelopes, versioned
        interview.py        # WS endpoint: transport only

    security/               # JWT, hashing, invite tokens, the RBAC matrix
    observability/          # structured logging, request/turn timing, metrics
  tests/
    unit/                   # domain + adapters' fakes. Milliseconds, no Docker.
    integration/            # DB, MinIO, WS, real queries against real Postgres
    e2e/                    # full interview + grading with fake AI providers
    fixtures/               # recorded LLM/STT responses, sample CVs, rubrics
```

## The five rules that make this tree worth having

**1. `domain/` imports nothing from the outside.** No FastAPI, no SQLAlchemy, no
HTTP client. The interview state machine and rubric scoring are plain functions
over plain data. The payoff is concrete: the brief demands tests for interview
state transitions and for scoring determinism, and here they run in
milliseconds with no container, no audio and no API key. If `machine.py` ever
needs a database session, the design has gone wrong.

**2. Every external dependency has an interface and a fake.** `adapters/*/base.py`
defines the contract, one file implements it for real, `fake.py` implements it
deterministically. This is not architectural fashion: "test suite passing
without paid external AI calls" is a deliverable, and this is the mechanism.
The fakes are also what make grading-consistency tests meaningful — same input,
same output, every run.

**3. The WebSocket layer is transport, nothing else.** `ws/interview.py` parses
frames, authenticates, hands audio to the session service and streams events
back. It owns no conversation state. State lives in the LangGraph checkpoint in
Postgres. That single rule is what makes disconnect/resume work: the socket
dying destroys nothing, because the socket never held anything.

**4. Candidate and recruiter surfaces are separate modules, not one module with
a role check inside.** `api/candidate/` and `api/v1/` are different trees with
different response schemas. A candidate must never receive a rubric — not
hidden in the UI, not present-but-unrendered in JSON. Separate schemas make the
guarantee structural; an `if role ==` sprinkled through shared handlers makes it
a promise you have to audit.

**5. `config.py` is the only file that reads the environment.** Every address,
port, bucket and model path comes from settings. No `localhost` typed anywhere
else. This is what keeps the topology a deployment parameter — the same code
boots as one node or with the database and worker moved to a remote host.

## Frontend tree

```
frontend/
  src/
    main.tsx                # entrypoint
    app/router.tsx          # /login /jobs /jobs/:id /candidates/:id | /interview/:token
    lib/        query.ts  ws.ts  audio.ts
    api/                    # one module per resource, typed
    components/ui/          # shadcn primitives
    features/
      jobs/  rubrics/  candidates/  scorecard/  assistant/
      interview-room/
        useInterviewSocket.ts   # the single owner of the WS connection
        useMicCapture.ts        # getUserMedia -> encoded frames
        usePlaybackQueue.ts     # queue TTS chunks; cancel on barge-in
```

The interview room has exactly one component that owns the socket. Two
components opening sockets, or a reconnect that does not cancel the old one, is
the bug that produces duplicate sessions — and the brief calls out duplicate
session starts specifically.

## Where the diagrams map onto this

- **C4 Container** — the five processes above, plus Postgres, Redis, MinIO, Nginx.
- **C4 Component** — the inside of the API container: `api/` → `services/` →
  `domain/` / `repositories/` / `adapters/`, arrows one way only.
- **Sequence** — crosses `ws/` → `services/interview_session` → `graphs/interview`
  → `adapters/`; the diagram is wrong if an arrow skips a layer.
- **ERD** — `db/models/`, one aggregate per file.
- **LangGraph** — `graphs/interview/` and `graphs/grading/`.

If a diagram cannot be drawn against this tree, one of the two is wrong. That
is the point of doing both.
