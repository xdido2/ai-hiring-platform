# Code layout & entrypoints

The target tree, the rule behind every boundary, and the processes that start
the system. Written before the code so the first file lands in the right place.

A layout is not decoration: it is where the review questions get answered.
"How do you test the interview logic without audio?" is answered by the tree
below, or it is not answered at all.

## Processes (entrypoints)

The system is four processes, not one. Each is a separate entrypoint and a
separate box in the C4 container diagram.

| Process | Entrypoint | Responsibility |
| --- | --- | --- |
| API + WebSocket | `backend/src/app/main.py` | HTTP endpoints, WS transport for the interview room. Holds one model: Silero VAD. |
| Background worker | `backend/src/app/worker.py` | Ingestion, embedding, grading, finalizing recordings. Holds no models: embeddings and reranking are gateway calls. |
| Migrations | `backend/alembic.ini` + `migrations/` | Schema versioning. Runs to completion, then exits. |
| Frontend | `frontend/src/main.tsx` | Recruiter portal + candidate room. Nginx serves the build. |

**There was a fifth: `speech_server.py`.** It existed because local Whisper and
Piper cost 0.5-1 GB resident and seconds to load, so they needed exactly one
owner that both the API and the worker reached over the broker. With STT and TTS
hosted ([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md))
there is no model to own: `adapters/stt` and `adapters/tts` are network clients
for the Zehnmind gateway, and whoever needs speech calls them directly. One
process fewer, and two Redis-streams hops out of the turn path.

The gateway does not stream speech
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)):
STT takes whole files and TTS returns whole files. So the STT adapter uploads
one pause-bounded chunk per call, the TTS adapter synthesizes one sentence per
call, and the turn-level choreography — which chunk to close, which sentence to
send, what to cancel on barge-in — lives in `services/voice_pipeline.py`.

What stays local is **Silero VAD, inside the API**, loaded in `lifespan`. It is
~2 MB, so the reason is not memory: barge-in has to cancel playback within 300 ms
without a network round trip, and the VAD's pause events are what close each
STT chunk while the candidate is still talking. Since
[ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md) it is the only
model in the system: the worker's embedder and reranker moved to the gateway
too. See [constraints.md](constraints.md).

## Backend tree

```
backend/
  pyproject.toml            # deps, ruff, mypy, pytest config
  alembic.ini
  migrations/versions/      # one file per schema change, reviewed like code
  src/app/
    main.py                 # ASGI app factory: routers, middleware, lifespan
    worker.py               # ARQ WorkerSettings: task list, startup/shutdown
    # speech_server.py      # removed by ADR-0011: STT and TTS are hosted
    cli.py                  # admin: seed, reindex, run-eval
    config.py               # Settings from env. No literal host or port anywhere else.
    deps.py                 # FastAPI dependencies: session, current principal, role guards

    domain/                 # pure Python. No FastAPI, no SQLAlchemy, no network.
      interview/
        state.py            # what an interview IS: phase, covered topics, budget
        machine.py          # legal transitions, turn/time budget, when to follow up
        policy.py           # how a rubric criterion turns into the next question
        chunking.py         # VAD events -> where an STT chunk closes (chunk pause, min length, 25 s cap)
        sentences.py        # LLM text so far -> the next complete sentence for TTS
      rubric/
        scoring.py          # criterion -> score, deterministic given inputs
        evidence.py         # quote + timestamp validation: a score without evidence is invalid
      documents/
        chunking.py         # document text -> retrieval chunks (not audio; see interview/chunking.py)
        sanitation.py       # strip/neutralize instructions hidden in candidate CVs
      text/
        normalize.py        # one form for Uzbek apostrophes (ʻ ʼ ' ‘ ’ `) before matching or search

    adapters/               # every external dependency, behind one interface + a fake
      gateway/    client.py  limiter.py             # Zehnmind: one HTTP client; slot limiter per pool, in Redis
      llm/        base.py  zehn.py  fake.py         # streamed chat; reports the model that answered
      stt/        base.py  zehn.py  fake.py         # one chunk in, words with timings out; not a model
      tts/        base.py  zehn.py  fake.py         # one sentence in, PCM out; not a model
      vad/        base.py  silero.py                # the one model in the system
      embeddings/ base.py  zehn.py  fake.py         # BGE-M3, 1024-dim, batched; fake is deterministic
      reranker/   base.py  zehn.py  fake.py         # Qwen3-Reranker-4B, 0-1 scores
      storage/    base.py  minio.py  local.py

    db/
      session.py            # engine, session factory
      models/               # SQLAlchemy models, one file per aggregate
    repositories/           # SQL per aggregate. Transaction boundaries visible here.

    services/               # use-cases: orchestrate domain + repos + adapters
      jobs.py  applications.py  ingestion.py  retrieval.py
      interview_session.py    # start/resume/end, idempotency, concurrency cap
      voice_pipeline.py       # chunks up while the candidate talks; sentences out; cancel on barge-in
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
frames, authenticates, hands audio to the voice pipeline and streams events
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
port, bucket and model id comes from settings — including the gateway's base
URL, the one project key (`ZEHN_API_KEY`, a secret), and the model ids
`glm-5.3-flash`, `zehn-whisper`, `omnivoice`, `zehn-embed` and `zehn-rerank`.
No `localhost` typed anywhere else. This is what keeps the topology a deployment
parameter — the same code boots as one node or with the database and worker
moved to a remote host — and it keeps a vendor's model rename a configuration
change.

## Two placements worth arguing

**Why the slot limiter lives in Redis, not in the adapter's memory.** The
gateway allows 4 concurrent calls per service for the whole project, and the
LLM, embeddings and reranking share one of those pools
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
The API and the worker both draw from those pools, and they are separate
processes. A semaphore inside one process cannot see the other's calls, so two
correct-looking limiters would together overrun the quota and turn it into 429s
in the middle of a live turn. One counter per pool (`stt`, `tts`, `llm`) in the
Redis that already holds the session cap is the smallest thing both processes
can agree on. Priority is part of the same counter: a live turn first, then the
recruiter assistant, then worker jobs. While any session is live the worker may
hold at most one `llm` slot. `adapters/gateway/limiter.py` is the only module
that knows the numbers.

**Why the chunk and sentence rules are domain functions.** Deciding where an
STT chunk closes, or where a sentence ends in a half-streamed reply, decides
`NFR-01` and `FAIR-10`, so it has to be testable exhaustively. As pure functions
over plain data — VAD events in, chunk boundaries out; text so far in, the next
sentence out — they run in the millisecond suite against recorded VAD traces
and awkward text (abbreviations, numbers, a reply that never ends a sentence),
with no network, no audio device and no key. `services/voice_pipeline.py` only
does the I/O around them: it uploads, queues and cancels. The same reasoning
puts `domain/text/normalize.py` in the domain: quote verification (`FR-E-06`)
and keyword search must fold `ʻ` and `'` identically, and one tested function
is how that stays true.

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
        usePlaybackQueue.ts     # queue synthesized sentences; cancel on barge-in
```

The interview room has exactly one component that owns the socket. Two
components opening sockets, or a reconnect that does not cancel the old one, is
the bug that produces duplicate sessions — and the brief calls out duplicate
session starts specifically.

## Where the diagrams map onto this

- **C4 Container** — the four processes above, plus Postgres, Redis, MinIO, Nginx,
  and the Zehnmind AI gateway as the one external AI system.
- **C4 Component** — the inside of the API container: `api/` → `services/` →
  `domain/` / `repositories/` / `adapters/`, arrows one way only.
- **Sequence** — crosses `ws/` → `services/interview_session` /
  `services/voice_pipeline` → `graphs/interview` → `adapters/`; the diagram is
  wrong if an arrow skips a layer.
- **ERD** — `db/models/`, one aggregate per file.
- **LangGraph** — `graphs/interview/` and `graphs/grading/`.

If a diagram cannot be drawn against this tree, one of the two is wrong. That
is the point of doing both.
