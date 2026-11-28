# Architecture design pack

Phase 2 deliverables. Diagram sources are plain text so they stay editable and
reviewable in diffs: the C4 model as Structurizr DSL, the schema as DBML, and
sequences and LangGraph as hand-written Mermaid
([ADR-0010](decisions/0010-structurizr-dsl-and-dbml-for-diagrams.md)).

**Phase 1 lives in [../requirements/](../requirements/)** — requirements with
IDs, the interview edge-case catalogue, the fairness risk register and the
security boundaries. This pack is how those requirements get built; that pack is
what this one answers to. The nine places where this design did not yet carry a
requirement have been closed; the finding and the fix for each are recorded in
[../requirements/open-questions.md](../requirements/open-questions.md) §6.

## Start here

- [constraints.md](constraints.md) — hardware budget and the options it rules out.
- [stack.md](stack.md) — **the decided technology picks**, what each was chosen
  over, and what is deliberately not used.
- [code-layout.md](code-layout.md) — target tree, process entrypoints, boundary rules.
- [workflow.md](workflow.md) — how the work is sliced, the slice backlog, review loop.
- [build-order.md](build-order.md) — **what to write, phase by phase.** Which services exist in which phase, and the trap that bites in each.
- [spike-voice-latency.md](spike-voice-latency.md) — first measurement, gates several decisions.
- [decisions/](decisions/) — ADRs.
- [diagrams/](diagrams/) — the Phase 2 diagram sources. **Start with the ERD.**

## Required diagrams

All four drawn — 15 diagrams. Index: [diagrams/README.md](diagrams/README.md).
The C4 and ERD diagrams are generated from a model; the Mermaid in those two
documents is output, not source.

- [x] **ERD** — [diagrams/erd.md](diagrams/erd.md). 18 tables in four views,
      exact field types, the constraints that carry the product requirements,
      the deletion path, and the index list with the query each one serves.
- [x] **C4** — [diagrams/c4.md](diagrams/c4.md). System Context, Container,
      and Component (the inside of the API process, mapped onto the directory
      tree).
- [x] **Sequence** — [diagrams/sequences.md](diagrams/sequences.md). CV
      ingestion; session start with the device check, consent and admission
      control; live interview turn (VAD → chunked STT → graph → sentence TTS)
      with barge-in;
      disconnect and resume mid-interview; post-interview grading with the
      recruiter approval gate.
- [x] **LangGraph** — [diagrams/langgraph.md](diagrams/langgraph.md). Both
      graphs: nodes, conditional edges as exact predicates, persisted state
      slices, the human review interrupt, checkpoint and retry behaviour.

What is still missing from Phase 2: most of the ADRs. Five are written
([0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md),
[0010](decisions/0010-structurizr-dsl-and-dbml-for-diagrams.md),
[0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md),
[0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md),
[0013](decisions/0013-hosted-embeddings-and-reranking.md)); eight more are
scoped and writable now, listed in [decisions/README.md](decisions/README.md).
The diagrams record the decisions and the reasoning, but several choices named
in them deserve their own one-pager — see the trade-off list below.

## Settled design decisions

Recorded here so later diagrams do not quietly contradict them.

| Decision | Choice | Where it is argued |
| --- | --- | --- |
| Identity model | one `users` table with a `role` enum | [erd.md](diagrams/erd.md) |
| Primary keys | `uuid` everywhere | [erd.md](diagrams/erd.md) |
| Tenancy | single pool, no `organizations` | [erd.md](diagrams/erd.md) |
| Conversation state | LangGraph Postgres checkpoint, addressed by `thread_id`; our tables never duplicate it | [erd.md](diagrams/erd.md) |
| Rubric mutability | versioned and immutable once interviewed against | [erd.md](diagrams/erd.md) |
| AI provider | one Zehnmind gateway for every AI call, one project key | [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) |
| LLM | hosted `glm-5.3-flash` behind a provider interface, no local vLLM | [constraints.md](constraints.md), [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) |
| Speech inference | hosted: pause-chunked STT, sentence-level TTS; only Silero VAD runs here | [ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md), [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) |
| Retrieval models | hosted BGE-M3 (1024-dim) and Qwen3-Reranker-4B; the worker holds no model | [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md) |
| Processes | four: API+WS, worker, migrations, frontend | [code-layout.md](code-layout.md) |
| Diarization | out of scope — speakers are labelled by the protocol | [constraints.md](constraints.md) |
| Interview language | per-job field; **Uzbek is the primary demo language** (`Q-05`); `en` and `ru` spoken as far as their measurement allows | [constraints.md](constraints.md), [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) |

## Trade-offs

Argued in the diagram documents; the ones still marked **ADR** need their own
one-pager because they are the questions a defense will push hardest on.

| Trade-off | Where it is argued now | Still needs an ADR |
| --- | --- | --- |
| How interview state and audio survive a disconnect or worker restart | [sequences.md](diagrams/sequences.md) §4, [langgraph.md](diagrams/langgraph.md) | — |
| What gets written to history when the candidate barges in | [sequences.md](diagrams/sequences.md) §3, [langgraph.md](diagrams/langgraph.md) | — |
| How rubric criteria drive follow-up questions | [langgraph.md](diagrams/langgraph.md) conditional edges | — |
| Idempotency: no duplicate sessions, no duplicate grading jobs | [erd.md](diagrams/erd.md) constraints, [langgraph.md](diagrams/langgraph.md) | — |
| Prompt-injection containment for candidate resumes | [sequences.md](diagrams/sequences.md) §1, `trust_level` in [erd.md](diagrams/erd.md) | **ADR** — the layers, and what they do not cover |
| How scoring stays deterministic and reproducible | [langgraph.md](diagrams/langgraph.md) "Determinism, and its limit" | **ADR** — including the honest limit of a hosted LLM |
| pgvector vs. a dedicated vector DB | index notes in [erd.md](diagrams/erd.md) | **ADR** |
| Chunking strategy for CVs, job specs and reference docs | sketched in [sequences.md](diagrams/sequences.md) §1 | **ADR** — needs the measured version |
| Hosted speech vs. local STT/TTS inference | [ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md) — decided 2026-11-27: hosted, VAD stays local | — |
| Utterance-level STT vs. true incremental streaming | [ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) — neither: pause-chunked upload, because the gateway has no streaming STT. ADR-0011's "streaming" rested on an assumption (`A-13`) the vendor falsified | — |
| Local vs. hosted embeddings and reranking | [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md) — decided 2026-11-27: hosted | — |
| SQLModel vs. SQLAlchemy + separate Pydantic schemas | [ADR-0001](decisions/0001-sqlalchemy-models-and-separate-pydantic-schemas.md) — decided: SQLAlchemy + separate schemas | — |
| Nginx serving the SPA vs. FastAPI serving it | [backend-skeleton.md](backend-skeleton.md) | **ADR** — short |
| What each interview language promises | [constraints.md](constraints.md); Uzbek TTS is no longer in doubt — the gateway has 22 native Uzbek voices ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)) | **ADR-0009** — needs WER on real speech per language |
| Candidate audio and CV text sent to a third-party processor (one counterparty since ADR-0012) | [ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md) consequences, [../requirements/security-boundaries.md](../requirements/security-boundaries.md) §1 | **ADR** — needs the provider's data terms (`Q-08`) |
