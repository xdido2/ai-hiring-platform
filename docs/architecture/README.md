# Architecture design pack

Phase 2 deliverables. Diagram sources live here as Mermaid so they stay
editable and reviewable in diffs.

## Required diagrams

- [ ] **C4** — System Context, Container, Component (web app, API, workers,
      speech/LLM services, storage, internal modules).
- [ ] **Sequence** — CV ingestion; live interview turn (VAD → STT → graph →
      TTS) with barge-in; disconnect and resume mid-interview; post-interview
      grading with recruiter approval.
- [ ] **ERD** — tables, relationships, constraints, indexing boundaries.
      Includes interview sessions, turns, audio segments and rubric scores.
- [ ] **LangGraph** — two graphs: the live interview state machine and the
      grading/verification graph. Show nodes, conditional edges, persisted
      state slices, human review interrupts, checkpoint and retry boundaries.

## Trade-offs to write up

- pgvector vs. a dedicated vector DB.
- Chunking strategy for CVs, job specs and reference docs.
- How interview state and audio survive a disconnect or worker restart.
- Utterance-level STT (VAD-segmented) vs. true incremental streaming.
- What gets written to conversation history when the candidate barges in.
- How rubric criteria drive follow-up questions.
- How scoring stays deterministic and reproducible across runs.
- Prompt-injection containment for candidate-supplied resumes.
- Idempotency: no duplicate interview sessions, no duplicate grading jobs.
