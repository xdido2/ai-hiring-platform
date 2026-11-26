# Stack — the decided picks

The brief (§4) gives options, not an architecture, and asks for the picks to be
justified. [constraints.md](constraints.md) already rules out whole categories on
memory grounds; this document names what is actually used, what it was chosen
over, and what it costs.

Rule applied throughout: **a dependency has to earn its resident memory.** On a
host with ~4.5 GB of working budget, "nice to have" is a decision against
something else.

## 1. Language and runtime

| Choice | Why | Risk |
| --- | --- | --- |
| Python 3.12 (**recommend changing from the current 3.14 pin**) | FastAPI, SQLAlchemy and asyncpg are fine on 3.14, but the speech and retrieval stack is native wheels: CTranslate2, onnxruntime, numpy. Wheel availability on a new minor for arm64 macOS lags, and building CTranslate2 from source on 8 GB is a lost day | If 3.14 wheels exist for all four, staying on 3.14 is free. Retiring this is a ten-minute check — see §8 |
| `uv` for dependency and venv management | Fast, lockfile-based, already in use | — |
| Ruff + mypy `strict` | Already configured. Strict mypy on `domain/` is what keeps the pure core honest | Strict mode on adapter code with untyped third-party libraries needs per-module overrides |

## 2. API and real-time

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Web framework | **FastAPI** | Litestar | Dependency injection maps directly onto the role guards the brief grades, and `fastapi[standard]` already brings httpx for tests |
| Real-time transport | **WebSocket** (one socket per interview) | SSE + POST | The interview is bidirectional streaming audio. SSE would need a second channel for the upstream, and reconnect logic in two places |
| Validation | **Pydantic v2**, separate schemas per audience | SQLModel | [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md): a candidate response must be structurally unable to carry a rubric field |
| Config | **pydantic-settings** | env vars read ad hoc | One file reads the environment ([code-layout.md](code-layout.md) rule 5) |

## 3. Data and migrations

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Database | **PostgreSQL 17** (`pgvector/pgvector:pg17` image) | — | Relational constraints are this design's defence: 18 tables, partial unique indexes, cross-column CHECKs |
| ORM | **SQLAlchemy 2.x async** | — | Mature async support; `Mapped[]` typing works with strict mypy |
| Driver | **psycopg3 recommended, asyncpg currently pinned** | — | See §8: the official LangGraph Postgres checkpointer is built on psycopg3. Running asyncpg for the app and psycopg3 for the checkpointer means two drivers and two pools in one process. Standardizing on psycopg3 trades a little raw throughput for one driver |
| Migrations | **Alembic**, async env, naming convention set before migration 1 | — | [build-order.md](build-order.md) explains why the naming convention cannot be added later |

## 4. Retrieval

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Vector store | **pgvector**, HNSW index | Qdrant, Milvus, Weaviate, Chroma | The corpus is 3-6 documents per job ([../requirements/domain-study.md](../requirements/domain-study.md) §5). A separate vector service costs 200-400 MB and a second consistency boundary to solve a scale problem this product does not have |
| Keyword half | **Postgres full-text** (`tsvector`, `ts_rank`) | Elasticsearch, BM25 library | Hybrid search needs both halves in one query plan; a second engine for 500 chunks is not defensible |
| Fusion | **Reciprocal rank fusion** | weighted score blending | No score normalization needed across two incomparable scales |
| Embeddings | **`multilingual-e5-small`** (384 dim), served via ONNX | BGE-M3 (2.2 GB), OpenAI embeddings | Multilingual is non-negotiable — EN/RU/UZ ([constraints.md](constraints.md)) — and changing the model later means re-embedding everything. 384 dim keeps the index small |
| Reranking | **FlashRank** (ONNX cross-encoder) | bge-reranker-base (~1.1 GB), Cohere/Jina (paid, network in the hot path) | Tens of MB, milliseconds, runs on CPU. Recall@k with and without it gets reported either way (`NFR-16`) |
| Document parsing | **pypdf** + **python-docx** | unstructured, tika | Text extraction only, no rendering ([../requirements/security-boundaries.md](../requirements/security-boundaries.md) `SEC-13`). `unstructured` pulls a large dependency tree |

## 5. Storage, queue, cache

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Object storage | **MinIO** | Garage, SeaweedFS | S3-compatible, well-documented Python SDK, and the brief names it. Holds session audio, CVs, reference docs |
| Queue | **ARQ** | Celery, Taskiq, Dramatiq, RabbitMQ, NATS | Async-native, Redis-only, one worker process, no prefork pool. Celery's model means a second broker concept and a heavier resident footprint for three job types |
| Cache & coordination | **Redis** | Valkey | Session locks, the concurrency cap, the ARQ broker. One service doing three jobs that all need the same thing: fast atomic operations |
| Audio processing | **FFmpeg** | — | Mixing per-turn segments into the session recording, format conversion |

## 6. Speech

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| VAD | **Silero VAD**, ONNX build | WebRTC VAD | Far better on noisy home audio than WebRTC's energy-based detector, and the ONNX build avoids PyTorch entirely |
| STT | **faster-whisper** (CTranslate2), `base`/`small` int8 | OpenAI Whisper (PyTorch), Deepgram, hosted STT | 4x faster than reference Whisper at the same accuracy, int8 quantization fits the budget, and it runs locally so no per-minute cost and no transcript leaving the host |
| TTS | **Piper** (ONNX) | XTTS, Kokoro, ElevenLabs, OpenAI TTS | 80-150 MB per voice, real-time on CPU, and `ru_RU` voices exist. Kokoro is good but its language coverage does not include Russian; XTTS is too heavy |
| Diarization | **none** | PyAnnote | Speaker identity is structural in the protocol ([constraints.md](constraints.md)) |
| Uzbek TTS | **undecided, pending measurement** | — | No `uz_UZ` voice in the Piper catalog. May conclude Uzbek is text-mode only (`FAIR-13`) |

## 7. LLM and orchestration

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Orchestration | **LangGraph** | PydanticAI, custom engine | The brief requires checkpointed state, human-in-the-loop interrupts and resume after restart. LangGraph provides all three as primitives; a custom engine would be re-implementing persistence and getting it wrong under deadline |
| Checkpointer | **Postgres checkpointer** (`langgraph-checkpoint-postgres`) | in-memory, SQLite | Resume after an API restart requires the checkpoint to outlive the process (`FR-D-07`) |
| LLM | **hosted API behind a provider interface** | vLLM, local serving | No CUDA, no budget for a 7B model ([constraints.md](constraints.md)). The interface is also what lets the suite pass with fakes (`FR-H-04`) |
| Provider & model | **pending `Q-01`** | — | Blocked on keys. The interface means this is a configuration change, not a rewrite |
| LangChain | **not used beyond what LangGraph needs** | LangChain chains, agents, retrievers | Retrieval here is two SQL queries and a reranker call. A chain abstraction over that adds indirection and a large dependency tree for nothing |

## 8. Frontend

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Framework | **React + Vite + TypeScript** | Next.js | No SSR requirement and no need for a routing framework; Vite's dev server is lighter on 8 GB and the build is a static bundle Nginx serves |
| Styling / UI | **Tailwind + shadcn/ui + Lucide** | Material, Chakra | Components are copied into the repo rather than imported as a dependency, so they are editable and reviewable |
| Server state | **TanStack Query** | Redux Toolkit Query | Cache invalidation per resource is what a pipeline dashboard needs |
| Client state | **Zustand**, only for the interview room | Redux, Context | The interview room has genuine client state (connection phase, playback queue, mic level). Everything else is server state |
| Audio capture | **Web Audio API + AudioWorklet** | MediaRecorder alone | Streaming fixed-size frames to VAD needs raw PCM access. `MediaRecorder` emits container chunks on its own schedule, which is the wrong shape for frame-aligned VAD |
| Playback | **Web Audio queue with cancel** | `<audio>` element | Barge-in must stop playback within 300 ms (`NFR-02`), which means owning the buffer queue |
| Waveform | **WaveSurfer.js** | custom canvas | Transcript-synced playback in the recruiter portal |

## 9. Infrastructure and testing

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Containers | **Docker Compose**, one file | Kubernetes, Swarm | Deliverable 3 is "boots cleanly via Docker Compose" |
| Reverse proxy | **Nginx** | Caddy, Traefik | Serves the SPA build, proxies `/api`, upgrades the WebSocket. Smallest resident footprint of the three |
| Tests | **pytest + pytest-asyncio + httpx**, real Postgres for integration | mocked DB | The authorization and constraint guarantees are database behaviour; mocking them tests nothing |
| E2E | **Playwright** | Selenium | The interview room needs a real browser with a fake audio device |
| Observability | **structured logging + OpenTelemetry SDK** | Langfuse self-hosted, Prometheus + Grafana | Langfuse self-hosted needs its own Postgres and ClickHouse — more memory than the application. Per-turn stage timings go to structured logs and the ERD columns that already exist |
| Evaluation | **own scripts** | Ragas | Our metrics are Recall@k, verdict variance and quote-verification rate: deterministic, cheap, no LLM judge. Ragas would add an LLM-as-judge dependency and paid calls to measure things that do not need judging |

## 10. The decision that shapes all of them: no PyTorch

Every model in the stack runs on **ONNX Runtime or CTranslate2**, not PyTorch:
Silero VAD (ONNX), faster-whisper (CTranslate2), Piper (ONNX), embeddings
(ONNX), FlashRank (ONNX).

The payoff is concrete: PyTorch is ~2.5 GB of wheels and 300-500 MB resident
before a single model loads. On a 4.5 GB budget that is a tenth of everything,
spent on a framework whose training features are useless here — nothing in this
product trains, fine-tunes or back-propagates. It also keeps the worker image
small enough to rebuild quickly, which matters when iterating under a deadline.

The cost: model choice is limited to what ships or converts to ONNX, which is
part of why `multilingual-e5-small` and FlashRank are the picks above rather
than larger alternatives.

## 11. Dependency risks to retire before coding starts

Three checks, none of which need API keys or approval, each cheap now and
expensive later.

| # | Risk | Check | If it fails |
| --- | --- | --- | --- |
| 1 | **Python 3.14 wheels** for `ctranslate2`, `onnxruntime`, `numpy`, `pypdf` on arm64 macOS | `uv pip download` each into a temp directory and see whether a wheel or a source tarball comes back | Pin 3.12 — a one-line change today, a lost day in week three |
| 2 | **Driver split**: the Postgres checkpointer is built on psycopg3 while the app is pinned to asyncpg | Read the LangGraph persistence page and confirm which driver the Postgres saver requires | Either standardize the app on psycopg3, or accept two drivers and document why |
| 3 | **Uzbek TTS** has no Piper voice | Covered by the language measurement (`FAIR-13`) | Uzbek becomes text-mode only, stated rather than hidden |

## 12. Deliberately not used

The brief's option lists are long, and reading all of them is a week nobody has.
What is being skipped, and why, so the absence is a decision:

| Not using | Reason |
| --- | --- |
| vLLM, local LLM serving | No CUDA, no memory ([constraints.md](constraints.md)) |
| BGE-M3 embeddings, bge-reranker-base | 2.2 GB and 1.1 GB respectively |
| PyAnnote diarization | Solves a problem the protocol does not have |
| Qdrant, Milvus, Weaviate, Chroma | A second service and a second consistency boundary for a 500-chunk corpus |
| Celery, Dramatiq, RabbitMQ, NATS JetStream | ARQ covers three job types on the Redis that is already there |
| SQLModel | [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md) |
| LangChain chains, agents, retrievers | Indirection over two SQL queries |
| Langfuse self-hosted, Prometheus, Grafana | More memory than the application being observed |
| Ragas | LLM-as-judge dependency for metrics that need no judge |
| Next.js | No SSR requirement; a lighter dev server matters here |
| Deepgram, ElevenLabs, OpenAI TTS/STT | Per-minute cost, network latency inside the turn budget, and candidate audio leaving the host. Kept as a fallback the provider interface already allows |
| Hosted embeddings | Re-embedding the corpus becomes a billed operation, and the model becomes someone else's version decision |
