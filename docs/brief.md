# Project 03: AI Hiring Platform

- **Project ID:** AI-APP-03
- **Product Type:** Full-Stack AI Web Application
- **Difficulty:** Advanced
- **Suggested Duration:** 5-7 working days
- **Primary Focus:** HR screening workflows, real-time voice interviewing, RAG-grounded evaluation, and LangGraph orchestration

## 1. Product Vision & Real-World Scenario

Hiring teams spend hundreds of hours reviewing resumes, coordinating schedules, and running repetitive 30-minute first-round phone screens, only to end up with vague, inconsistent notes. Meanwhile, qualified candidates wait weeks for a basic screening call.

Build **AI Hiring Platform**, a complete web application where HR teams and hiring managers publish job openings with evaluation rubrics and technical reference docs, candidates apply with their CVs and complete a live spoken AI screening interview in the browser, and recruiters review full audio playback, synced transcripts, and quote-verified scorecards to approve or advance candidates.

### End-User Journey

1. A recruiter logs into the HR dashboard, creates a job opening (for example, "Backend Python Engineer"), uploads the job specification, technical/company reference materials, and a structured scoring rubric (required skills, must-check topics, red flags, interview duration/question limits).
2. Candidates apply by uploading their resume/CV (or recruiters import candidates in bulk). The system parses each CV, compares it against the job requirements and reference materials, surfaces tailored probing topics, and generates a unique screening invite link.
3. The candidate opens their invite link, tests their microphone, and enters a **Live Spoken Interview Room**. An AI interviewer greets them by voice, explains the format, asks role-specific and resume-specific questions out loud, listens to their spoken answers, handles natural pauses or interruptions, and asks adaptive follow-up questions whenever an answer is vague or contradicts their CV. If the candidate's browser refreshes or disconnects mid-interview, they can rejoin and resume cleanly from where they left off.
4. After the interview ends, background workers finalize the full recording and run an automated **Verification & Grading Pipeline** that evaluates every rubric criterion, matches technical claims against uploaded reference material, attaches exact spoken quotes and timestamps as evidence, and flags borderline or uncertain scores for recruiter review.
5. In the recruiter portal, the hiring team reviews the candidate pipeline, plays back the interview synced with the transcript, inspects rubric scores and evidence quotes, overrides or approves final screening decisions, and uses a **Recruiter AI Assistant** (via chat or voice) to compare candidates across the applicant pool.

## 2. Core Product Features

### 2.1 Job, Rubric & Knowledge Management

- Role-based access separating HR/recruiters/hiring managers from candidates (candidates can only access their own invite and session; recruiters manage jobs, rubrics, and candidate reviews).
- Job opening lifecycle management (draft, open, paused, closed) and pipeline stage tracking for candidates (applied, invited, screening in progress, pending review, shortlisted, rejected).
- Document ingestion for job specs, company handbooks, technical evaluation guides, scoring rubrics, and candidate resumes (PDF, DOCX, TXT) stored in MinIO and indexed for hybrid search and reranking.

### 2.2 Live Voice Screening Interview

- Browser-based real-time interview experience over WebSocket using VAD + STT for candidate speech and natural TTS for the AI interviewer.
- Adaptive conversational flow driven by an interview state machine: warm introduction, CV-based probing, core rubric topics, dynamic follow-ups when answers are shallow or inconsistent, and polite wrap-up within configured turn/time budgets.
- Handle real-world edge cases gracefully: microphone silence/timeouts, user barge-in while the interviewer is speaking, invalid audio chunks, mid-session disconnects, and session resumption without restarting from question one.
- Record and persist the full session audio cleanly in object storage for recruiter playback and auditability.

### 2.3 Quote-Verified Scoring & Human Decision Gate

- Async post-interview evaluation workflow that scores each rubric dimension, summarizes strengths and gaps, and checks technical answers against the uploaded job/reference docs via RAG + reranking.
- Every score, strength, or concern must link to verifiable evidence (exact candidate quote + timestamp from the interview, or specific resume section).
- Built-in human-in-the-loop review: borderline candidates or high-impact stage changes (advance to final round / reject) pause for explicit recruiter confirmation/override with an audit log of who decided and why.

### 2.4 Recruiter Comparison & Voice Assistant

- Candidate comparison dashboard allowing recruiters to filter, rank, and inspect candidates side-by-side per job opening.
- Recruiter chat and **Voice Assistant** (STT + TTS + RAG + reranking) to query across applications and interview transcripts (for example, *"Which candidates demonstrated real experience with database migrations, and what did they actually say?"*) with clickable links to exact audio timestamps and CV excerpts.

## 3. Project Lifecycle & Architecture Design

Follow this three-phase workflow:

1. **Phase 1: Requirements & Problem Discovery:** Study the recruiting flow, live interview edge cases, grading fairness risks, and candidate/recruiter security boundaries before designing anything.
2. **Phase 2: Architecture & Design (Before Implementation):** Before writing application code, design your own system and submit four types of architecture diagrams:
   - **C4 Diagrams:** System Context, Container, and Component views showing the web app, API, workers, AI/speech services, storage, and internal modules.
   - **Sequence Diagrams:** End-to-end interactions covering core flows (such as CV ingestion, live interview turns, disconnect/resume recovery, and post-interview grading/approval).
   - **Database Diagrams:** Entity-Relationship diagram modeling your chosen tables, relationships, constraints, and indexing boundaries.
   - **LangGraph Design Diagrams:** Graph topology and state-flow views for both the live interview state machine and the post-interview grading/verification graph, showing nodes, conditional edges, persisted state, human review interrupts, and checkpoint/retry behavior.
3. **Phase 3: Build, Test & Evaluate:** Implement the containerized web application incrementally, verify correctness under failure/concurrency tests, and measure retrieval, grading consistency, and voice turn latency.

### Diagramming Tool Options

Choose any tool that lets you keep editable diagram sources alongside your repository:

- Mermaid (Markdown-native diagrams, great for C4, Sequence, ERDs, and LangGraph state/flow graphs)
- Draw.io / diagrams.net
- Excalidraw
- PlantUML
- Structurizr (specialized for C4 models)
- D2
- dbdiagram.io (specialized for Database ERDs)

## 4. Recommended Technology Stack & Options

You are building a complete web application. Focus your primary engineering rigor on the **real-time interview orchestration, speech pipeline, RAG grounding, verification workflows, and backend state management**. You are encouraged to use coding agents to build a clean, functional frontend for both the recruiter dashboard and the candidate interview room.

The options below define what tools you can choose from, not a single forced architecture. Justify your picks in your design phase.

### Backend, Data & Infrastructure

| Layer | Options |
| --- | --- |
| API & Real-Time Server | FastAPI, Litestar, WebSockets, Server-Sent Events (SSE) |
| Validation & ORM | Pydantic, SQLAlchemy 2.x, SQLModel |
| Persistence & Migrations | PostgreSQL, Alembic |
| Vector Search | pgvector, Qdrant, Milvus, Weaviate, Chroma |
| Object Storage | MinIO, Garage, SeaweedFS (S3-compatible) |
| Async Jobs & Broker | Celery, ARQ, Taskiq, Dramatiq, NATS JetStream, RabbitMQ, Redis Streams |
| Cache & Coordination | Redis, Valkey |
| Media & Audio | FFmpeg, Silero VAD, WebRTC VAD |
| Containers & Reverse Proxy | Docker, Docker Compose, Nginx, Caddy, Traefik |
| Testing | Pytest, HTTPX, Playwright |

### AI Components

| Capability | Options |
| --- | --- |
| LLM Orchestration | LangGraph, PydanticAI, custom stateful workflow engine |
| Language Models | vLLM (OpenAI-compatible), OpenAI, Anthropic, Google Gemini |
| Embeddings | Sentence-Transformers (BGE-M3, Qwen3-Embedding), Text Embeddings Inference, OpenAI Embeddings |
| Reranking | BGE-Reranker, Cohere Rerank, Jina Reranker, FlashRank |
| Speech-to-Text & Diarization | faster-whisper, PyAnnote Audio, OpenAI Whisper, Deepgram |
| Text-to-Speech | Kokoro, Piper, XTTS, ElevenLabs, OpenAI TTS |
| Observability & Evaluation | OpenTelemetry, Prometheus, Grafana, Langfuse, Ragas |

### Frontend Web Application

| Layer | Options |
| --- | --- |
| Web Framework | React, Next.js, Vite, TypeScript |
| Styling & UI Components | Tailwind CSS, shadcn/ui, Radix UI, Lucide |
| State & Data Fetching | TanStack Query, Zustand |
| Audio & Media UI | WaveSurfer.js, Web Audio API, MediaRecorder, WebSocket streaming client |

## 5. Engineering Expectations & Constraints

Designing the database schema, interview state transitions, API contracts, WebSocket protocol, and LangGraph workflows is your responsibility.

- **Architecture Ownership:** Justify your design decisions before implementation (for example: how interview state and audio are persisted on disconnect, how rubric criteria guide follow-up turns, and how scoring stays deterministic and reproducible).
- **Checkpoint & Crash Resilience:** An active interview or pending recruiter approval must survive API/worker restarts without losing conversation history, audio recordings, or rubric progress.
- **Fairness & Grounded Grading:** Scores must come from explicit rubric criteria and verified transcript quotes, never unconstrained LLM impressions. Guard against prompt injection hidden inside uploaded candidate resumes.
- **Concurrency & Rate Limits:** Prevent duplicate session starts or duplicate scoring jobs for the same interview, and bound concurrent voice sessions and external AI calls cleanly.
- **Security & Access Control:** Enforce strict separation between candidate and recruiter endpoints; candidates must never view rubrics, internal notes, or other applicants' data.
- **Reproducible Local Stack:** All services (frontend, API, workers, database, vector store, broker, MinIO, reverse proxy) must boot cleanly via Docker Compose.

## 6. Verification & Quality Bar

- Write automated tests covering resume/rubric ingestion, prompt-injection safeguards, interview state transitions, WebSocket streaming/disconnect/resume behavior, authorization boundaries between candidates and recruiters, idempotent scoring retries, and end-to-end interview + grading flows using mocked AI providers.
- Create a small evaluation set of sample job rubrics, resumes, and mock interview transcripts to measure and report:
  - Rubric/reference retrieval quality (such as Recall@k with and without reranking).
  - Grading consistency and quote-citation accuracy across repeated runs.
  - Real-time voice turn latency during live interview simulation.

## 7. Documentation & Resources

### Diagramming Tools

- [Mermaid](https://mermaid.js.org/)
- [Draw.io](https://www.drawio.com/)
- [Excalidraw](https://excalidraw.com/)
- [PlantUML](https://plantuml.com/)
- [Structurizr](https://structurizr.com/)
- [D2](https://d2lang.com/)
- [dbdiagram.io](https://dbdiagram.io/)

### Backend, Data & Infrastructure

- [FastAPI](https://fastapi.tiangolo.com/)
- [Pydantic](https://docs.pydantic.dev/)
- [SQLAlchemy](https://docs.sqlalchemy.org/)
- [SQLModel](https://sqlmodel.tiangolo.com/)
- [Alembic](https://alembic.sqlalchemy.org/)
- [PostgreSQL](https://www.postgresql.org/docs/)
- [pgvector](https://github.com/pgvector/pgvector)
- [Qdrant](https://qdrant.tech/documentation/)
- [Milvus](https://milvus.io/docs)
- [MinIO](https://min.io/docs/)
- [Celery](https://docs.celeryq.dev/)
- [ARQ](https://arq-docs.helpmanual.io/)
- [NATS JetStream](https://docs.nats.io/nats-concepts/jetstream)
- [RabbitMQ](https://www.rabbitmq.com/docs)
- [Redis](https://redis.io/docs/)
- [FFmpeg](https://ffmpeg.org/documentation.html)
- [Docker](https://docs.docker.com/)
- [Nginx](https://nginx.org/en/docs/)
- [Pytest](https://docs.pytest.org/)
- [HTTPX](https://www.python-httpx.org/)

### AI, RAG & Speech

- [LangGraph](https://langchain-ai.github.io/langgraph/)
- [LangChain](https://python.langchain.com/docs/)
- [PydanticAI](https://ai.pydantic.dev/)
- [OpenAI API](https://platform.openai.com/docs/)
- [vLLM](https://docs.vllm.ai/)
- [Sentence Transformers](https://www.sbert.net/)
- [Text Embeddings Inference](https://huggingface.co/docs/text-embeddings-inference/)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [PyAnnote Audio](https://github.com/pyannote/pyannote-audio)
- [Silero VAD](https://github.com/snakers4/silero-vad)
- [Deepgram](https://developers.deepgram.com/)
- [ElevenLabs](https://elevenlabs.io/docs)
- [Piper TTS](https://github.com/rhasspy/piper)
- [OpenTelemetry](https://opentelemetry.io/docs/)
- [Langfuse](https://langfuse.com/docs)
- [Ragas](https://docs.ragas.io/)

### Frontend

- [React](https://react.dev/)
- [Next.js](https://nextjs.org/docs)
- [Vite](https://vite.dev/)
- [TypeScript](https://www.typescriptlang.org/docs/)
- [Tailwind CSS](https://tailwindcss.com/docs)
- [shadcn/ui](https://ui.shadcn.com/)
- [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/overview)
- [WaveSurfer.js](https://wavesurfer.xyz/)
- [MDN WebSockets API](https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API)
- [MDN MediaStream Recording API](https://developer.mozilla.org/en-US/docs/Web/API/MediaStream_Recording_API)

## 8. Deliverables

1. Git repository with clear commit history.
2. Architecture design pack containing editable C4, Sequence, Database, and LangGraph design diagrams plus written rationale for key trade-offs.
3. Full-stack containerized web application (recruiter portal + candidate interview room, FastAPI backend, workers, storage, reverse proxy, Docker Compose).
4. Automated test suite passing without paid external AI calls.
5. Evaluation dataset and brief report of retrieval, grading consistency, and latency measurements.
6. Clear README with setup instructions and a demonstration showing job/rubric creation, candidate voice interview (including disconnect/resume), recruiter scorecard inspection, and cross-candidate Q&A.

## 9. Stretch Goals

- Add anti-cheat or signal checks (such as detecting suspiciously long off-screen pauses or mismatched speaker voice consistency across turns).
- Add multi-language screening interviews (auto-switching or configurable interview language).
- Support bulk CSV candidate import and automated interview invitation emails/webhooks.
- Add configurable interviewer personas/voices per job role.
