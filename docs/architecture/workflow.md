# How this project gets built

The method, the slice backlog, and the review loop. Read once, then live by the
backlog.

## The unit of work is a vertical slice

Not "a week on models, then a week on endpoints". One slice cuts through every
layer and ends with something visible: migration → model → repository →
service → endpoint → test → the piece of UI that shows it.

Horizontal layers feel productive and hide integration problems until the end,
when there is no time left. A vertical slice forces the mismatch to surface on
day one, while it is cheap. It also means that at any moment the project is
demonstrable — which matters when the deadline is fixed and the demo is a
deliverable.

Rule: **do not start the next slice until the current one is visible in the
browser and its tests are green.** Half-finished slices are the thing that
sinks fixed-deadline projects.

## The loop inside one slice

1. **Decide, if there is a decision.** Write the ADR first, not after. A
   decision you can explain in one page is a decision you can defend.
2. **Write the contract first.** The SQL migration, the response schema, or the
   WS message shape — before the logic. The contract is what the next slice
   leans on.
3. **Write the test that fails.** For domain logic, always. For CRUD, one
   authorization test minimum: the brief grades separation between candidate and
   recruiter endpoints.
4. **Write the code until the test passes.**
5. **Send it to review.** Diff plus the question you are unsure about.
6. **Commit.** Small, imperative, English, one idea per commit.

## The approval gate

Nothing in the backlog below starts until the design is approved. The provider
key arrived on 2026-11-27 — one project key for the Zehnmind gateway
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md))
— so approval is now the only gate. Until then the work is Phase 1 and Phase 2: the
requirements pack in [../requirements/](../requirements/) and the remaining
ADRs. The nine design corrections that Phase 1 turned up are applied — the
finding and its closure are both recorded in
[../requirements/open-questions.md](../requirements/open-questions.md) §6.

The one exception is **measurement**. With STT and TTS hosted
([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)),
only the VAD stage of the voice spike is local. The vendor was named on
2026-11-27 and the key is in hand, so **S0 is unblocked and first**. It matters
more than before: the gateway streams neither STT nor TTS, so the turn is
rebuilt around pause-chunked uploads and sentence-level synthesis, and its
estimated 1.4-2.2 s TTFA straddles `NFR-01`. ADR-0012 records the first
single-call readings; S0 turns them into p50/p95 per stage.

The retrieval measurements — Recall@k over chunking variants and with/without
reranking (`NFR-16`) — also run against the gateway now that embeddings and
reranking are hosted ([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)).
With the key in hand they need nothing but the eval corpus. Those are the
decisions in [../requirements/open-questions.md](../requirements/open-questions.md)
§4 that can be retired while implementation waits.

## Slice backlog

In this order. The order is the risk order, not the comfort order. S1 begins
after the gate above.

| # | Slice | Done when |
| --- | --- | --- |
| S0 | Voice latency spike (throwaway) — **unblocked: needs the key, which is in hand, not approval** | Measured TTFA table + findings committed, split by which side of the network each stage is on. See [spike-voice-latency.md](spike-voice-latency.md) |
| S1 | Skeleton: Compose, config, health, Alembic, lint, pytest | `docker compose up` boots; `/health` returns 200; empty test suite green |
| S2 | Auth + RBAC | Recruiter and candidate tokens; a candidate hitting a recruiter endpoint gets 403, proven by test |
| S3 | Jobs + rubrics CRUD, lifecycle states | Recruiter creates a job with a rubric in the browser |
| S4 | Document ingestion pipeline | Upload a PDF → MinIO → parsed → chunked → embedded → rows in pgvector, as an idempotent background job |
| S5 | Hybrid retrieval + reranking | Query returns grounded chunks; Recall@k measured with and without reranking |
| S6 | Candidates, CV parse, invite links | Candidate applies, gets a unique invite token that only opens their own session |
| S7 | Interview state machine in `domain/` | Transitions, turn budget and follow-up policy fully unit-tested. No audio, no network, no DB |
| S8 | Interview over WS — **text mode** | Full interview end to end by typing; kill the browser mid-interview and resume at the same question |
| S9 | Grading graph + quote verification | Every score carries a verified quote with a timestamp; re-running the job twice does not double-write |
| S10 | Recruiter portal: pipeline, scorecard, playback synced to transcript | Recruiter reviews and overrides a decision; audit log records who and why |
| S11 | Voice: real audio path — pause-chunked STT, sentence-level TTS, barge-in, recording finalize | Spoken interview works; interrupting the interviewer stops playback, cancels the TTS and LLM calls in flight, and is handled in history; TTFA recorded per turn |
| S12 | Evaluation set + report + README walkthrough | Retrieval, grading consistency and latency numbers written up |

**Why text mode (S8) before voice (S11).** Voice is transport over a
conversation that already works. Debugging a state machine through a
microphone, VAD thresholds and audio buffers at the same time means never
knowing which layer is broken. Get the interview correct in text — disconnect,
resume, budgets, follow-ups, checkpoints — then swap the transport. The spike
(S0) already proved the audio path is feasible, so nothing is being deferred on
faith.

**Why the state machine (S7) is its own slice.** It is the core of the product
and the thing to be interrogated hardest. It deserves to exist as pure, tested
logic rather than as behaviour tangled into a WS handler.

## Commits and history

The brief asks for a clear commit history, and it is read as evidence of how
the work actually went.

- One idea per commit. `Add rubric criterion model and migration`, not
  `wip stuff`.
- Imperative mood, English, under ~70 characters in the subject.
- A commit should leave the suite green. A commit that cannot be green on its
  own belongs squashed into the one that fixes it.
- ADRs land in the same commit as the first code they justify, or just before.
- Work on `main` directly while slices are small; branch when a slice is risky
  enough that you might abandon it.

## Preparing for the defense while building, not after

Collect evidence as it is generated. It cannot be reconstructed later.

- Every non-obvious decision becomes an ADR the day it is made.
- Every measurement (latency, Recall@k, grading variance) gets committed as a
  file, with the date and the machine state.
- Keep a `docs/` note of what broke and how it was found — failure stories are
  the most convincing answer to "did you actually build this?".
- For every slice, be able to answer: what did I choose, what did I reject, and
  what does it cost me.

## How to use the review loop

I do not write application code on this project — by your call, and it is the
right one for something you have to defend. What I do:

- **Design review.** Diagrams, schemas, contracts, ADRs; I argue against your
  choices before they become code.
- **Code review.** Send a diff or point at files; I look for correctness,
  boundary leaks (domain importing SQLAlchemy, a role check inside a shared
  handler), missing tests and the failure cases you did not think about.
- **Explaining unfamiliar APIs** — in prose and diagrams, not snippets, so what
  lands in the repo is typed by you after you understood it.
- **Devil's advocate before the defense.** Ask me to attack a decision; better
  it breaks here.

What to send for review: the diff, one sentence on what the slice was meant to
do, and the thing you are least sure about. That last part is where the useful
review lives.
