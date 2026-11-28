# S1: backend skeleton — the entrypoint contract

What `backend/src/app/main.py` and its neighbours must contain, and what S1
deliberately leaves out. Checked against the project's FastAPI conventions
skill, so the patterns here are current (`Annotated` dependencies, return types
over `response_model`, `fastapi dev`, native OpenTelemetry).

**S1 contains no business logic.** No jobs, no rubrics, no interviews. It is the
frame everything else is screwed into. If you find yourself writing a rubric
model, you have left S1.

## Before the first line: make `app` importable

`uv init` created a project without a build backend, so with the `src/` layout
nothing can `import app` — tests, Alembic and the worker all break in the same
confusing way. Fix it in `backend/pyproject.toml` first:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/app"]

[tool.fastapi]
entrypoint = "app.main:app"

[tool.pytest.ini_options]
testpaths = ["tests"]
```

Then `uv sync` installs the project in editable mode and `from app.config import
...` works from every process. The `[tool.fastapi]` entrypoint means
`fastapi dev` needs no path argument.

Note: the old `.venv` is still at the repository root while the project now
lives in `backend/`. Run `uv sync` inside `backend/` and delete the root one, or
your editor will keep pointing at the wrong interpreter.

## `config.py` — the only file that reads the environment

A `pydantic-settings` class, one instance, cached. Everything the stack needs to
be told: database URL, Redis URL, MinIO endpoint and bucket names, JWT secret
and lifetime, allowed CORS origins, the concurrent-interview cap, and the AI
gateway: its base URL, its one project key (`ZEHN_API_KEY`, held as a secret),
the five model ids and the slot limits per pool
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
Docker Compose does not read a shell profile, so the key reaches the API and
worker containers only through their `environment`; the frontend never sees it.

Two rules that pay off later:

- No default that points at a real host. `localhost` as a default is how a test
  run ends up talking to your dev database. Required fields with no default
  fail loudly at startup instead.
- A `provider` field per adapter (`llm_provider`, `stt_provider`, …) whose value
  selects the real implementation (`zehn`) or the fake. This is the switch the test suite
  flips, and the reason tests cost nothing to run.

## `main.py` — the API entrypoint

A `create_app() -> FastAPI` factory, plus `app = create_app()` at module level
for the CLI. The factory matters for tests: each test can build an app with
different settings instead of fighting one global instance.

Inside the factory, in this order:

1. **`lifespan`** — an async context manager. On startup: create the SQLAlchemy
   engine and session factory, the Redis pool, the storage client, and the
   adapter registry built from settings. Hand them to `app.state`. On shutdown:
   close all of it. Use `lifespan=`, not the removed `on_event` hooks.

   One model does belong here, and exactly one: **Silero VAD**, loaded once at
   startup ([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
   STT, TTS, the LLM, embeddings and reranking are all gateway calls
   ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md),
   [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)), so if
   anything in this process — or the worker — starts loading weights, something
   has gone wrong. What `lifespan` builds instead is **one shared HTTP client for
   the gateway**, kept alive for the process, so the TLS handshake is paid at
   startup and never inside a turn.
2. **`max_body_size`** — an app-wide byte limit, raised only on the document
   upload route. CV upload is an unauthenticated-adjacent surface; an unbounded
   body on an 8 GB machine is a one-request outage. Enforced on received bytes,
   so a `Content-Length` check is not a substitute.
3. **Middleware** — request id generation, structured JSON logging with that id,
   and request duration. The interview path later needs per-turn timing; build
   the habit here.
4. **CORS** — origins from settings. The Vite dev server runs on the host while
   the API runs in Compose, so this is needed from day one and must not be `*`.
5. **Routers** — `api/v1/router.py`, `api/candidate/`, `api/ws/`. Prefix, tags
   and shared dependencies are declared on each `APIRouter`, not repeated in
   `include_router`. The candidate router carries the candidate guard as a
   router-level dependency, so a new candidate endpoint cannot forget it.
6. **Exception handlers** — one place that maps domain exceptions to HTTP status
   codes. This is what keeps `domain/` and `services/` free of `HTTPException`
   and therefore testable without FastAPI.

## `/health` is two endpoints, not one

- **Liveness** — the process answers. No dependencies touched. Nginx and
  Compose use it to know the container is up.
- **Readiness** — Postgres, Redis and MinIO each respond, reported per
  dependency. This is what tells you *which* service is down when the stack
  misbehaves, and it is the endpoint Compose healthchecks should gate on.

Collapsing them into one endpoint that pings the database means a slow database
makes the container look dead and get restarted, which makes the database
slower.

## Dependency style

`deps.py` holds `Annotated` aliases, not bare `Depends` calls scattered through
handlers: a session dependency using `yield` for cleanup, a current-principal
dependency, and separate recruiter / candidate guards. Define each as a type
alias once and reuse it — the signature stays readable and the guard is
impossible to misspell.

Handlers declare return types and let FastAPI filter the response. Use `def`
rather than `async def` whenever the body calls anything blocking; a blocking
call inside `async def` will work and quietly ruin the event loop under
concurrent interviews.

## The rest of S1

- **`worker.py`** — ARQ `WorkerSettings` with an empty task list and a startup
  hook that builds the same adapter registry. Proves the worker boots and
  reaches Redis.
- **Alembic** — configured to import `app.db.models` metadata, with one empty
  revision generated and applied. Alembic reading settings from `config.py`,
  not from `alembic.ini`, so there is one source of truth for the database URL.
- **Compose** — Postgres with pgvector, Redis, MinIO, API, Nginx. Healthchecks
  with `depends_on: condition: service_healthy`, a migration step that runs to
  completion before the API starts, named volumes for Postgres and MinIO data.
- **Lint and types** — Ruff for lint and format. The FastAPI conventions skill
  recommends `ty` over mypy; either is fine, but pick one now and keep the suite
  green from the first commit.
- **One test** — the readiness endpoint against a real Postgres. Not a mocked
  one: the point is proving the wiring, and it establishes the integration-test
  fixture everything later reuses.

## Done when

`docker compose up` boots every service; liveness returns 200; readiness
reports all three dependencies healthy; `alembic upgrade head` runs clean from
empty; `pytest` is green; `ruff check` is clean.

## Two decisions this slice forces

Write both as ADRs before the code, they are short.

- ~~SQLAlchemy models + separate Pydantic schemas, or SQLModel?~~ **Decided:**
  [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md).
  SQLAlchemy 2.x models in `db/models/`, separate Pydantic schemas organised by
  audience, and a handler's return type is never a class from `db/models/`. S1
  should set up the type checker so that violating that rule fails the suite.
- **Nginx serving the built frontend, or `app.frontend()`?** FastAPI can serve a
  built SPA directly, which would simplify Compose. The brief asks for a reverse
  proxy, so Nginx likely wins — but record that the alternative existed and what
  it would have cost.
