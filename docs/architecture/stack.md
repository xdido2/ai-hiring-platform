# Stack — the decided picks

The brief (§4) gives options, not an architecture, and asks for the picks to be
justified. [constraints.md](constraints.md) already rules out whole categories on
memory grounds; this document names what is actually used, what it was chosen
over, and what it costs.

Rule applied throughout: **a dependency has to earn its resident memory.** On a
host with ~4.5 GB of working budget, "nice to have" is a decision against
something else.

**Amended 2026-11-27, three times in one day.** Hosted keys were confirmed for
LLM, STT and TTS
([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
The vendor was then named, the **Zehnmind AI gateway**, and found to stream
neither STT nor TTS
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
Because the gateway also serves BGE-M3 and a 4B reranker, embeddings and
reranking went hosted too
([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)). §4, §6, §7,
§10, §11 and §12 are rewritten. Everything else stands. The rule above now
applies to exactly one local model, Silero VAD, and to the images that would
otherwise carry native wheels for nothing.

## 1. Language and runtime

| Choice | Why | Risk |
| --- | --- | --- |
| Python 3.12 (**recommend changing from the current 3.14 pin**) | FastAPI, SQLAlchemy and psycopg are fine on 3.14, but the VAD and parsing stack is native wheels: onnxruntime, numpy, pypdf. Wheel availability on a new minor for arm64 macOS lags | Smaller than it was: CTranslate2 left with ADR-0011, and the retrieval models' ONNX runtime left the worker with ADR-0013. Still a ten-minute check, see §11 |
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
| ORM | **SQLAlchemy 2.x async**, installed as `sqlalchemy[asyncio]` | — | Mature async support; `Mapped[]` typing works with strict mypy. The extra matters: SQLAlchemy 2.1 no longer pulls in `greenlet`, and the async engine refuses to import without it |
| Driver | **psycopg3** (`psycopg[binary]`, SQLAlchemy dialect `postgresql+psycopg://`), decided 2026-11-28 | asyncpg, which was pinned until then | The LangGraph Postgres checkpointer runs only on psycopg3 (§11, risk 2), so psycopg3 enters the process either way. Keeping asyncpg beside it would mean two drivers, two exception families and two sets of connection settings for one database. **It is still two pools, not one:** the checkpointer needs its own `psycopg_pool.AsyncConnectionPool` opened with `autocommit=True` and `row_factory=dict_row`, which SQLAlchemy's pool does not hand out, so both pools are sized explicitly against Postgres `max_connections`. asyncpg's raw speed is the price, and at two live sessions it is not measurable |
| Migrations | **Alembic**, async env, naming convention set before migration 1 | — | [build-order.md](build-order.md) explains why the naming convention cannot be added later |

## 4. Retrieval

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Vector store | **pgvector**, HNSW index | Qdrant, Milvus, Weaviate, Chroma | The corpus is 3-6 documents per job ([../requirements/domain-study.md](../requirements/domain-study.md) §5). A separate vector service costs 200-400 MB and a second consistency boundary to solve a scale problem this product does not have |
| Keyword half | **Postgres full-text** (`tsvector`, `ts_rank`) | Elasticsearch, BM25 library | Hybrid search needs both halves in one query plan; a second engine for 500 chunks is not defensible |
| Fusion | **Reciprocal rank fusion** | weighted score blending | No score normalization needed across two incomparable scales |
| Embeddings | **`zehn-embed`** = BGE-M3 on the gateway, 1024 dim, 8192 tokens per input ([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)) | `multilingual-e5-small` locally via ONNX, OpenAI embeddings | Multilingual is non-negotiable, and Uzbek is now the primary language (`Q-05`), where the small local model was the weakest link. Changing the model later means re-embedding everything, so `embedding_model` and `embedding_version` are stored and a committed canary vector detects a vendor-side model change (`FAIR-15`). Ingestion sends many chunks per call, because embeddings draw from the gateway's shared `llm` pool |
| Reranking | **`zehn-rerank`** = Qwen3-Reranker-4B on the gateway, 0-1 relevance score ([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)) | FlashRank (local ONNX), bge-reranker-base (~1.1 GB), Cohere/Jina (another vendor) | 0.15 s per call measured, a score scale usable for a cut-off, and an `instruction` field we write. It shares the `llm` pool with the LLM, so the limiter puts live turns first. Recall@k with and without it is still reported (`NFR-16`), and "without" is simply not making the call |
| Document parsing | **pypdf** + **python-docx** | unstructured, tika | Text extraction only, no rendering ([../requirements/security-boundaries.md](../requirements/security-boundaries.md) `SEC-13`). `unstructured` pulls a large dependency tree |

## 5. Storage, queue, cache

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Object storage | **MinIO** | Garage, SeaweedFS | S3-compatible, well-documented Python SDK, and the brief names it. Holds session audio, CVs, reference docs |
| Queue | **ARQ** | Celery, Taskiq, Dramatiq, RabbitMQ, NATS | Async-native, Redis-only, one worker process, no prefork pool. Celery's model means a second broker concept and a heavier resident footprint for three job types |
| Cache & coordination | **Redis** | Valkey | Session locks, the concurrency cap, the ARQ broker, and the gateway slot counters (`adapters/gateway/limiter.py`, pools `stt`, `tts`, `llm`). One service doing four jobs that all need the same thing: fast atomic operations shared by the API and the worker |
| Audio processing | **FFmpeg** | — | Mixing per-turn segments into the session recording, format conversion |

## 6. Speech

Rewritten by [ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)
and then by
[ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)
(both 2026-11-27). What it replaced: faster-whisper `base`/`small` int8 and
Piper, both local, in a dedicated speech process. What ADR-0012 corrected:
ADR-0011 assumed a provider that streams both ways, and the gateway streams
neither.

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Provider | **Zehnmind AI gateway** (`api.zehnmind.com/v1`, OpenAI-compatible) for every AI call, one project key `ZEHN_API_KEY` | a separate speech vendor with real streaming (ADR-0012 Option C) | The team supplied these keys, one vendor means one set of data terms (`Q-08`), and its Uzbek is the strongest measured. A streaming vendor stays the first lever if the spike lands above 2.5 s |
| STT | **pause-chunked upload to `zehn-whisper`** behind `adapters/stt/zehn.py` | faster-whisper locally; one upload per answer (ADR-0012 Option A) | The gateway takes files only, and its STT time grows with audio length (2.9 s → 0.58 s, 17.9 s → 1.63 s, 83 s → 16 s). Chunks close at short pauses and upload while the candidate talks, so only the tail chunk is on the critical path. Word timings with per-word probability come back on every chunk (`FR-G-03`, `EC-S-02`) |
| STT vocabulary | **`prompt` carries a per-job vocabulary** (job spec and rubric terms) and the previous chunk's last sentence | no prompt | Measured: without it, `PostgreSQL` came back as `pastkraskiy` (uz) and `postgres creole` (en); with it, both were spelled right. Russian still writes English terms in Cyrillic either way. Never carries recruiter notes or other candidates' data |
| TTS | **sentence-level synthesis on `omnivoice`** behind `adapters/tts/zehn.py`, voice **`sevara`** by default | Piper, XTTS, Kokoro; synthesizing the whole reply | The gateway returns whole files, so the LLM stream is cut at sentence ends (`domain/interview/sentences.py`) and the first sentence is synthesized while the rest generates. 22 built-in voices, all Uzbek speakers. Voice cloning is not used |
| VAD | **Silero VAD**, ONNX, **in the API process** | provider-side endpointing, WebRTC VAD | Two jobs no provider can do for us: cancel playback within 300 ms of barge-in (`NFR-02`), and decide where chunks close (`domain/interview/chunking.py`). There is no upstream stream to gate any more, but VAD still decides what gets uploaded, so silence and interviewer playback are never billed |
| Streaming vs utterance | **pause-chunked** ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)) | streaming upstream (not offered); transcribe-after-end-of-speech | ADR-0011 settled this as "streaming" on an assumption (`A-13`) the gateway falsified. Chunk pause, minimum chunk length and the end-of-turn window (`NFR-03`) are three settings the spike tunes; a chunk pause longer than the window degenerates to utterance-level |
| Rationing | **one Redis-backed limiter per gateway pool** (`adapters/gateway/limiter.py`) | discovering limits from `429`s | 4 concurrent calls per service per project, shared by every key. Priority live > assistant > worker |
| Diarization | **none** | PyAnnote; the gateway's diarization and speaker profiles | Speaker identity is structural in the protocol: inbound frames are the candidate, synthesized audio is the interviewer ([constraints.md](constraints.md)). Speaker profiles are voiceprints, which are biometric data |
| Audio format | **16 kHz mono PCM internally**, Opus from the browser | provider-native formats end to end | One internal format keeps VAD frame-aligned and the recording mixable. The TTS returns 24 kHz; the adapter asks for raw PCM and resamples at its own edge (`A-05`) |

## 7. LLM and orchestration

| Layer | Choice | Over | Why |
| --- | --- | --- | --- |
| Orchestration | **LangGraph** | PydanticAI, custom engine | The brief requires checkpointed state, human-in-the-loop interrupts and resume after restart. LangGraph provides all three as primitives; a custom engine would be re-implementing persistence and getting it wrong under deadline |
| Checkpointer | **Postgres checkpointer** (`langgraph-checkpoint-postgres`) | in-memory, SQLite | Resume after an API restart requires the checkpoint to outlive the process (`FR-D-07`) |
| LLM | **hosted API behind a provider interface** | vLLM, local serving | No CUDA, no budget for a 7B model ([constraints.md](constraints.md)). The interface is also what lets the suite pass with fakes (`FR-H-04`) |
| Provider & model | **`glm-5.3-flash` on the Zehnmind gateway** ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)) | — | Chat completions with SSE streaming, tools and `json_schema` output; first token in ~0.2 s measured. The model id lives in config. **The served model is stored, not the requested one**: a request for `glm-5.3-flash` was answered as `glm-5.2-private`, so `llm_model` takes the response's `model` field (`FAIR-15`). The card's `available` flag read `false` while the model answered, so readiness is a real call. Its context window is not published (`Q-16`, `A-10`) |
| Reasoning | **`reasoning_effort` per call** | one setting for everything | The model reasons before answering, and the reasoning counts against `max_tokens`. The gateway sends `low` when the request has none, which suits interview turns; grading can ask for `high` or `max` and must raise `max_tokens` to match, or the answer ends with `finish_reason = length` |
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

## 10. The decision that used to shape all of them: no PyTorch

**Demoted on 2026-11-27, and worth stating as a demotion rather than deleting.**

Until speech went hosted this was the sharpest line in the stack: every model ran
on ONNX Runtime or CTranslate2, never PyTorch, because PyTorch is ~2.5 GB of
wheels and 300-500 MB resident before a single model loads — a tenth of a 4.5 GB
budget spent on a framework whose training features are useless to a product that
never trains, fine-tunes or back-propagates. With faster-whisper and Piper in the
stack, that rule was load-bearing.

With STT and TTS at a provider, three local models remained for a few hours:
Silero VAD (~2 MB), `multilingual-e5-small` and FlashRank. Then the retrieval
pair went to the gateway too
([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)). **One local
model is left, Silero VAD, in the API process, and the worker loads nothing.**
VAD ships as ONNX anyway, so the rule still holds and the images stay small. It
is now a **build-size preference, not an architectural decision**. The honest
answer at a defense is that it was an architectural decision for two days and
the ground moved. What it bought in the meantime was a stack that did not have
to be unpicked when it did.

What used to survive, and no longer does: the ONNX-only limit was part of why
the retrieval picks were small. With retrieval hosted, the limit costs nothing.
The model choice there is bounded by what the gateway serves, which is the
vendor dependency ADR-0013 accepted.

## 11. Dependency risks to retire before coding starts

Each check is cheap now and expensive later. Risk 3 was retired on 2026-11-27
by reading the provider's guide and calling the gateway; it stays in the table
because its answer changed the design.

| # | Risk | Check | If it fails |
| --- | --- | --- | --- |
| 1 | **Python 3.14 wheels** for `onnxruntime`, `numpy`, `pypdf` on arm64 macOS. `psycopg-binary` is already checked: 3.3.9 ships cp314 wheels for macOS arm64 and Linux x86_64 and aarch64 (2026-11-28) | `uv pip download` each into a temp directory and see whether a wheel or a source tarball comes back | Pin 3.12 — a one-line change today, a lost day in week three. Smaller than it was: `ctranslate2`, the one that needed a C++ build, left with ADR-0011, and `onnxruntime` is now needed only by VAD in the API |
| 2 | ~~**Driver split**: the Postgres checkpointer is built on psycopg3 while the app is pinned to asyncpg~~ **Retired 2026-11-28** | `langgraph-checkpoint-postgres` 3.2.1 depends on `psycopg>=3.2` and `psycopg-pool>=3.2`, with no asyncpg path. Its README requires `autocommit=True` and `row_factory=dict_row` on the connections it is given | **The app moves to psycopg3 too** (§3), before the first migration and the first repository, while the switch is a dependency, one URL scheme and an `.env` line. `psycopg-pool` joins the dependencies with the checkpointer |
| 3 | ~~**Provider capability**: streaming STT with word-level timings, streaming TTS, and `uz` coverage~~ **Retired 2026-11-27** | Read [../aiaas-guide.html](../aiaas-guide.html) and called each service once | Word timings: **yes**, with per-word probability. `uz`: **yes**, and the best-supported language. Streaming STT and TTS: **no**, which is what [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) redesigned the voice path around |
| 4 | **Provider data terms** permit candidate audio and CV text (retention, training, residency) | Ask the provider; the guide only says to send data whose owners agreed. `Q-08` | Either a different provider, or synthetic-only candidates (`Q-02`) with that stated as a limitation |
| 5 | **What the gateway guide does not state** (`Q-16`): the requests-per-minute limit on our key, pricing per unit, the LLM's context window, and whether a key can be scoped without `face` and voice creation | Ask the provider; the `429` message names the per-minute limit if it is hit first | A low per-minute limit raises the minimum chunk length or drops the session cap to 1. A context window under 32k breaks `A-10`. No pricing leaves `NFR-19`'s ceilings blank. No scoped key means a leak reaches capabilities this product never uses |

## 12. Deliberately not used

The brief's option lists are long, and reading all of them is a week nobody has.
What is being skipped, and why, so the absence is a decision:

| Not using | Reason |
| --- | --- |
| vLLM, local LLM serving | No CUDA, no memory ([constraints.md](constraints.md)) |
| ~~BGE-M3 embeddings, bge-reranker-base~~ | **Reversed by [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md).** They were excluded for 2.2 GB and 1.1 GB of local memory; BGE-M3 is now the embedder, hosted, and a stronger reranker (Qwen3-Reranker-4B) replaced the local pick |
| `multilingual-e5-small`, FlashRank | Superseded by ADR-0013. The memory argument that chose them is gone, and what remained was a quality ceiling on Uzbek |
| PyAnnote diarization | Solves a problem the protocol does not have |
| The gateway's diarization and speaker profiles | Same reason as PyAnnote, and speaker profiles are voiceprints: biometric data with their own consent question |
| `zehn-face` (face detection, recognition, liveness) | The key reaches it, but the guide does not document it. Biometric identification would need its own ADR, consent and fairness analysis, and it solves no problem this product has. Not called, and a key scoped without it is requested (`Q-16`) |
| Voice cloning (`POST /v1/audio/voices`) | A cloned voice needs that person's consent and solves nothing: the 22 built-in voices are enough for an interviewer |
| Qdrant, Milvus, Weaviate, Chroma | A second service and a second consistency boundary for a 500-chunk corpus |
| Celery, Dramatiq, RabbitMQ, NATS JetStream | ARQ covers three job types on the Redis that is already there |
| SQLModel | [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md) |
| LangChain chains, agents, retrievers | Indirection over two SQL queries |
| Langfuse self-hosted, Prometheus, Grafana | More memory than the application being observed |
| Ragas | LLM-as-judge dependency for metrics that need no judge |
| Next.js | No SSR requirement; a lighter dev server matters here |
| Deepgram, ElevenLabs, OpenAI TTS/STT | Not excluded on principle: hosted speech is the decision ([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)), and the vendor is Zehnmind ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)). A streaming speech vendor is ADR-0012's Option C, held in reserve for a spike result above 2.5 s |
| faster-whisper, Piper, local speech inference | Superseded by ADR-0011. Still implementable behind `adapters/{stt,tts}` if provider data terms fail, which is why the interface exists |
| ~~Hosted embeddings~~ | **Reversed by [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md).** The objections stand and were accepted knowingly: re-embedding is a billed job, and the model is the vendor's version decision, which the committed canary vector detects |
