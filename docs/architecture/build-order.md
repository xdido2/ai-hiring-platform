# Build order, in phases

[backend-skeleton.md](backend-skeleton.md) says what the skeleton contains.
[workflow.md](workflow.md) says the unit of work is a vertical slice. This says
which services exist in which phase, so no infrastructure is installed before
something in the product needs it.

**The rule this document follows:** a phase ends with something that runs, and a
service is added in the phase where the first feature needs it — not earlier.

| Phase | Slice | Infrastructure | Ends with |
| --- | --- | --- | --- |
| 1 | S1 skeleton | **Postgres only** | `/health/ready` green, one migration, one test |
| 2 | S2 auth + RBAC | Postgres | login works, a candidate gets 403 on a recruiter route |
| 3 | S3 jobs + rubrics | Postgres | a job with a rubric created through the API |
| 4 | S4a document upload | **+ MinIO** | a PDF uploaded, parsed and chunked |
| 5 | S4b background ingestion | **+ Redis + ARQ** | embedding runs as an idempotent job against the gateway |
| 6 | S5+ retrieval, interview, grading | as needed | per [workflow.md](workflow.md) backlog |

Phases 1 to 3 are three real slices of product on **one** container. Redis, the
queue, MinIO and every AI adapter arrive later, each with the feature that
justifies it.

---

## Phase 1 — Postgres, and one endpoint that reads it

Nine small files. Nothing else exists yet: no auth, no models beyond what the
migration needs, no object storage, no queue, no adapters.

### What goes into `pyproject.toml`

Only the tooling that is missing, plus two fixes made on 2026-11-28. The
runtime deps — `fastapi[standard]`, `sqlalchemy[asyncio]`, `psycopg[binary]`,
`alembic`, `pydantic-settings` — are right for this phase.

- **`asyncpg` was replaced by `psycopg[binary]`** ([stack.md](stack.md) §3).
  The LangGraph checkpointer runs only on psycopg3, and swapping before the
  first migration cost a dependency, the URL scheme the settings enforce
  (`postgresql+psycopg://`) and the `.env` line. `psycopg-pool` arrives later,
  with the checkpointer.
- **`sqlalchemy` became `sqlalchemy[asyncio]`.** SQLAlchemy 2.1 no longer
  installs `greenlet` by default, and without it `create_async_engine` fails
  at import with `ImportError`, whatever the driver. A live connection test
  found it; with the old dependency list the async engine could never have
  started.

Add `pytest`, `pytest-asyncio` and `ruff` to the dev group. That is it. No
`redis`, no `boto3`, no `pyjwt`, no `argon2` — nothing in phase 1 can use them,
and an unused dependency is a version to maintain and a wheel to build on an
8 GB machine for nothing.

Config in the same file: `[tool.ruff]`, `[tool.mypy]` (you already have mypy),
and `asyncio_mode = "auto"` under pytest.

`fastapi[standard]` already brings `httpx`, so the test client is covered.

### `config.py` — six fields, not twenty

Written before compose, because compose must use exactly these variable names.

```
database_url        # no default. Required. A missing value fails at startup.
environment         # Literal["local", "ci", "production"]
log_level
cors_origins        # the Vite dev server runs on the host, outside compose
api_docs_enabled    # bool — see the note on docs_url below
```

Plus `model_config = SettingsConfigDict(env_file=".env", extra="forbid")` and
one `@lru_cache def get_settings()`.

The gateway settings (base URL, `ZEHN_API_KEY`, model ids), the provider
switches (`llm_provider`, `stt_provider`, …) and the JWT, MinIO and Redis
settings are **not** here yet. Each one is added in the phase that reads
it. A settings class listing services that do not exist is a readiness check
that cannot pass.

`.env.example` is committed with placeholders; `.env` stays ignored.

### `docker-compose.yml` — one service

Postgres, using the `pgvector/pgvector:pg17` image, a named volume, and a
`pg_isready` healthcheck.

Use the pgvector image from the start even though nothing has a vector column
until phase 5: the image choice is free now, and swapping the database image
later means recreating the volume.

Plus a one-shot `migrate` service running `alembic upgrade head` with
`depends_on: postgres: condition: service_healthy`. The API joins compose at the
end of this phase, depending on `migrate` with
`condition: service_completed_successfully`.

### `db/base.py` and `db/session.py`

`base.py` is twelve lines and the most consequential file in the phase:

```
class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={...})   # ix, uq, ck, fk, pk
```

> **Trap — `naming_convention` has to exist before migration #1.**
> Without it, Postgres names every index and constraint itself, Alembic
> autogenerate cannot match them against the models, and every later migration
> that drops or alters a constraint needs the generated name looked up by hand.
> With 18 tables, partial unique indexes and cross-column CHECKs
> ([diagrams/erd.md](diagrams/erd.md)) that is a slow leak for the whole
> project. Adding it after migration #1 means a migration that renames every
> constraint in the database. Adding it now costs one dict.

`session.py`: `create_async_engine(..., pool_pre_ping=True)` and
`async_sessionmaker(expire_on_commit=False)`. `expire_on_commit=False` matters
because with it on, every attribute access after `commit()` fires a fresh query
— inside a handler that means a lazy load after the transaction closed.

Create the engine in the app lifespan, not at import time. A module-level engine
connects during test collection and during `alembic` runs.

### Alembic, wired to the code

1. **Delete `sqlalchemy.url` from `alembic.ini`.** It currently reads
   `driver://user:pass@localhost/dbname`. Two sources of truth for the database
   URL is how a migration gets applied to the wrong database.
2. **`migrations/env.py`:** URL from `get_settings()`; `import app.db.models` so
   `Base.metadata` is populated; `target_metadata = Base.metadata`;
   `async_engine_from_config` with `connection.run_sync(...)` because the driver
   is psycopg in async mode; `compare_type=True` and `compare_server_default=True`.
3. **Migration 0001 — extensions only**, hand-written:
   `CREATE EXTENSION IF NOT EXISTS citext;` and `... vector;`. `citext` is for
   `users.email` in phase 2, `vector` for `document_chunks.embedding` in phase 5.
   `gen_random_uuid()` is core in Postgres 13+, so no `pgcrypto`.

   Extensions get their own revision so the migration creating a table with a
   `vector` column can never race the extension defining the type.

### `main.py` — rewrite, and the two health endpoints

`create_app(settings: Settings | None = None) -> FastAPI`, plus
`app = create_app()` at module level. The factory is what lets a test build an
app against test settings instead of fighting one global instance.

Inside: lifespan (engine + sessionmaker onto `app.state`) → CORS from settings →
routers → exception handlers. No body-size limit yet; there is no upload route
until phase 4. No adapter registry; there are no adapters.

Two health endpoints:

- `GET /health/live` — the process answers, touches nothing. This is what
  compose and a proxy restart on.
- `GET /health/ready` — Postgres responds, reported per dependency. In this
  phase that is a list of one, and it grows by one entry per phase.

Collapsing them means a slow database makes the container look dead, so it gets
restarted, which makes the database slower.

**Also change `docs_url="/"`.** This product has a candidate-facing surface, and
interactive API docs at the site root put the full recruiter endpoint list in
front of every candidate who opens the host. Move it to `/docs` and gate it on
`api_docs_enabled`.

### `deps.py` — one alias

```
SessionDep = Annotated[AsyncSession, Depends(get_session)]
```

`get_session` yields a session from `app.state.sessionmaker` and closes it.
Nothing else. The principal and the role guards arrive in phase 2; stubbing auth
you cannot yet test is how a guard ends up trusted without ever having been
exercised.

### One test

`tests/conftest.py` + `tests/integration/test_health.py`: `GET /health/ready`
against a **real** Postgres, asserting 200 and the dependency reported healthy.
Not mocked — the point is proving the wiring, and this fixture is what every
later integration test reuses.

`conftest.py` gets a test-settings fixture, an engine/session fixture, a
**transaction-per-test fixture that rolls back**, and an `httpx.AsyncClient`
over `ASGITransport` against `create_app(test_settings)`.

Write the rollback fixture now. Tests that commit to a shared database pass
individually and fail in a suite, and that cause takes an afternoon to find.

### Phase 1 is done when

`docker compose up` boots Postgres and the API; `/health/live` returns 200;
`/health/ready` reports Postgres healthy; `alembic upgrade head` runs clean from
empty and `alembic downgrade base` reverses it; `pytest` is green; `ruff check`
and `mypy` are clean.

And one check that specifically proves `env.py` is wired:
`alembic revision --autogenerate` on an unchanged model set must produce an
**empty** migration. If it emits operations, the metadata import or
`compare_type` is wrong, and every later autogenerate will be noise.

---

## Phase 2 — auth and RBAC

New dependencies, and only now: `pyjwt`, `argon2-cffi`. New settings:
`jwt_secret` (as `SecretStr`, no default), `jwt_algorithm`,
`access_token_ttl_sec`.

Order inside the phase:

1. `observability/logging.py` + a request-id middleware — half an hour, and it
   belongs before the first endpoint anyone debugs. A JSON formatter, a
   `request_id` per request carried in a `ContextVar`, method/path/status/
   duration logged. The interview path later needs per-turn timing and
   `interview_turns` has columns for it ([diagrams/erd.md](diagrams/erd.md)), so
   build the habit on a trivial route where it is free.
2. `db/models/enums.py` — the Python `Enum` classes, one source of truth.
3. `db/models/user.py` — the `users` table from [diagrams/erd.md](diagrams/erd.md).
4. Migration 0002 — the `user_role` type and the `users` table. Read the
   generated SQL before applying it; autogenerate is a draft.
5. `security/password.py`, `security/tokens.py` — pure functions, unit-tested
   with no database.
6. `repositories/users.py` — lookup by email, create.
7. `api/v1/schemas/auth.py` + `api/v1/auth.py` — login, `/me`.
8. `deps.py` grows the principal dependency and the two role guards. The
   candidate router carries its guard as a **router-level** dependency, so a new
   candidate endpoint cannot forget it.
9. The test that
   [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md)
   exists to make meaningful: a candidate token on a recruiter endpoint returns
   403, and a candidate response payload contains no rubric field.

> **Trap — decide the enum strategy before migration 0002.**
> The ERD has 23 Postgres enums. Alembic emits `CREATE TYPE` when it first
> generates a table using one, but it does **not** detect a *changed* enum:
> adding a value to `application_stage` produces an empty migration and the
> error surfaces at runtime as an invalid input value.
>
> Native Postgres enums (what the ERD assumes) are type-safe in the database and
> readable in `psql`; the cost is that every value change is a hand-written
> `ALTER TYPE ... ADD VALUE`, and a value cannot be removed at all. `VARCHAR` +
> `CHECK` makes value changes an ordinary constraint migration and loses the
> database-level type.
>
> I recommend native enums — this schema's whole defence is constraints in the
> database rather than promises in Python — with the rule written into
> `migrations/README`: *an enum value change is always a hand-written migration,
> never autogenerated.*

Per [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md),
step 7's schemas are separate classes and no handler returns a class from
`db/models/`.

---

## Phase 3 — jobs and rubrics

Still **Postgres only**. No new infrastructure, which is the point: this is the
largest CRUD surface in the product and it needs nothing installed.

`jobs`, `rubrics`, `rubric_criteria` from [diagrams/erd.md](diagrams/erd.md),
the job lifecycle transitions, and rubric versioning — including the
service-layer invariant that criterion weights sum to 1 on activation, and the
partial unique index allowing one `active` rubric per job.

Ends with a recruiter creating a job with a rubric through the API, and the first
piece of recruiter UI that shows it.

---

## Phase 4 — MinIO arrives

Adds: the MinIO service in compose, `boto3` or `minio`, the
`adapters/storage/` interface with its real and local implementations, and the
`minio_*` settings. `/health/ready` grows a second entry.

Scope: upload a document, store it, parse it, sanitize it, chunk it, and write
`document_chunks` rows with `embedding` left NULL. **Synchronously, in the
request.** No queue yet. A one-page PDF parses fast enough, and doing it in the
request makes a parse failure visible as a 4xx instead of a silent job.

> **Trap — the body-size limit must count received bytes.**
> CV upload is the one large-body route and this host has ~4.5 GB of headroom
> ([constraints.md](constraints.md)). A `Content-Length` check is not a limit: it
> trusts a header the client wrote. Enforce on bytes actually read, aborting
> mid-upload. One unbounded request is an outage here.

---

## Phase 5 — Redis and the queue arrive

Adds: Redis in compose, `redis` + `arq`, `worker.py`, the `redis_url` setting,
and a third entry in `/health/ready`.

The trigger is concrete: embedding a document is the first operation too slow to
hold a request open — it is a network call to the gateway's BGE-M3
([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)), and it can wait
for a slot or fail. That is when ingestion moves behind
`enqueue ingest_document(document_id)`, gains the checksum-based idempotency
from [diagrams/erd.md](diagrams/erd.md), and the first gateway code arrives:
`adapters/gateway/client.py`, the embeddings adapter with its deterministic
1024-dim fake, and the gateway settings.

**`adapters/gateway/limiter.py` lands here too, not with voice.** It is a
Redis-backed slot counter per gateway pool, and Redis arrives in this phase. The
worker's embedding batches are the first traffic that will later compete with a
live interview for the shared `llm` pool
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)),
so the limiter is written by the caller that needs it least urgently and is
already proven when S11 needs it most. Batch the embeddings call — many chunks
per request — from the first version.

The other helpers follow the same rule, landing with the slice that first needs
them: `domain/text/normalize.py` with S5, because the keyword half of hybrid
search has to fold Uzbek apostrophes, and S9 reuses it for quote verification;
`domain/interview/chunking.py`, `domain/interview/sentences.py` and
`services/voice_pipeline.py` with S11, the voice slice.

Deferring Redis this long is safe, with one thing noted so it is not a surprise:
the live interview (S8) needs Redis for the session lock and the concurrency cap
([diagrams/sequences.md](diagrams/sequences.md) §4). It will already be here by
then.

---

## One check worth doing this week, in any phase

The project pins Python 3.14. FastAPI, SQLAlchemy and the Postgres drivers are
fine there. The remaining native wheels are `onnxruntime` (Silero VAD only),
`numpy` and `pypdf` on arm64 macOS.

This got cheaper twice on 2026-11-27: `ctranslate2`, the dependency that would
have needed a C++ build on an 8 GB machine, left the stack with
[ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md);
the embedder and the reranker left with
[ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md), so the worker
image carries no native model runtime at all. Silero ships as an ONNX model
rather than needing PyTorch. What is left is one
`uv pip download` per package, five minutes. If a wheel is missing, pinning 3.12
is a one-line change today; the same discovery in week three, with the deadline
fixed, is a lost day.

It is the cheapest risk in the project to retire and the most expensive to
postpone, and it is independent of every phase above.
