# LangGraph design

Two graphs, as the brief requires: the live interview state machine and the
post-interview grading/verification graph. For each one: the state it persists,
the node topology, the conditional edges with their exact predicates, where the
checkpoint boundaries fall, and where it stops for a human.

**The boundary that makes these graphs testable.** The graph decides *what
happens next*; `domain/` decides *what is legal and what the next question
should be*. Nodes are thin — they read state, call a pure function from
`domain/interview/machine.py` or `domain/rubric/scoring.py`, call an adapter, and
write state back. All the logic worth unit-testing lives on the `domain/` side,
where it runs with no graph, no database and no LLM. A node with branching
business rules inside it is a design smell: the rules belong one layer down.

---

## Graph 1 — the live interview

### Persisted state

`graphs/interview/state.py`. Everything here survives a disconnect, an API
restart and a worker restart, because it is in the Postgres checkpoint keyed by
`interview_sessions.thread_id`.

| Field | Type | Why it is in the checkpoint |
| --- | --- | --- |
| `session_id` | `uuid` | Identity; ties back to the ERD rows |
| `phase` | `intro \| cv_probe \| rubric_topics \| follow_up \| wrap_up \| ended` | Where the conversation is |
| `language`, `mode` | enum | Snapshot from the job; cannot move mid-interview |
| `messages` | `list[Message]` | Conversation history. Interviewer turns stored **as actually played** (see barge-in) |
| `criteria` | `list[CriterionPlan]` | `(criterion_id, weight, probe_hint, status, attempts)` — the agenda |
| `current_criterion_id` | `uuid \| None` | What is being probed right now |
| `covered_criterion_ids` | `set[uuid]` | Agenda progress |
| `probing_topics` | `list[str]` | CV-derived topics from ingestion, consumed during `cv_probe` |
| `turn_count` | `int` | Budget counter |
| `elapsed_sec` | `int` | Budget counter. Accumulated from turn durations, **not** `now() - started_at` |
| `max_turns`, `max_duration_sec` | `int` | Snapshot of the budget |
| `followup_depth` | `int` | Consecutive follow-ups on the current criterion |
| `last_answer_assessment` | `AnswerAssessment \| None` | `(is_vague, contradicts_cv, confidence)` from the assess node |
| `end_reason` | enum \| None | Set once, on the way to `ended` |

**What is deliberately *not* in graph state:** audio bytes, the socket, turn
latency metrics, and the full text of a truncated interviewer question. Audio
goes straight to MinIO; metrics go to `interview_turns` columns; the untruncated
question is discarded on purpose. Graph state is the conversation, not the
transport.

**Why `elapsed_sec` is accumulated rather than computed.** A candidate who
disconnects for ten minutes has not spent ten minutes of their interview. Wall
clock would consume the budget during an outage that was not their fault.

### Topology

```mermaid
stateDiagram-v2
    direction TB
    [*] --> load_or_init

    load_or_init: <b>load_or_init</b><br/>Resume from checkpoint, or build<br/>the agenda from rubric + probing_topics
    greet: <b>greet</b><br/>Introduce, explain format and budget
    record_answer: <b>record_answer</b><br/>Append candidate turn, advance<br/>turn_count and elapsed_sec
    assess_answer: <b>assess_answer</b><br/>LLM: vague? contradicts the CV?<br/>which criterion does it satisfy?
    mark_covered: <b>mark_covered</b><br/>Move criterion to covered,<br/>reset followup_depth
    ask_followup: <b>ask_followup</b><br/>Probe the same criterion deeper,<br/>followup_depth += 1
    probe_cv: <b>probe_cv</b><br/>Question from probing_topics
    next_criterion: <b>next_criterion</b><br/>Highest-weight uncovered criterion<br/>→ question from probe_hint
    wrap_up: <b>wrap_up</b><br/>Thank, state next steps,<br/>invite final questions
    finalize: <b>finalize</b><br/>Set end_reason, enqueue<br/>finalize_and_grade

    load_or_init --> greet: phase == intro
    load_or_init --> record_answer: resumed mid-interview
    greet --> [*]: await candidate
    probe_cv --> [*]: await candidate
    next_criterion --> [*]: await candidate
    ask_followup --> [*]: await candidate

    record_answer --> finalize: budget_exhausted
    record_answer --> assess_answer: budget remains

    assess_answer --> ask_followup: needs_followup
    assess_answer --> mark_covered: answer_sufficient
    mark_covered --> probe_cv: probing_topics remain
    mark_covered --> next_criterion: uncovered criteria remain
    mark_covered --> wrap_up: agenda complete

    ask_followup --> next_criterion: followup_depth exhausted
    wrap_up --> finalize: candidate acknowledged
    finalize --> [*]

    note right of record_answer
        Checkpoint written after every node.
        A crash here resumes at the same
        question, not at question one.
    end note
    note right of assess_answer
        The only LLM call that is not a question.
        Returns structured output, so a parse
        failure is retryable without re-asking
        the candidate anything.
    end note
```

`await candidate` is not a node — it is the graph returning control. The socket
reconnects, a new candidate turn arrives, and `record_answer` is entered against
the same `thread_id`. Between those two moments the only thing that exists is
the checkpoint row.

### Conditional edges, as exact predicates

Every one of these is a pure function in `domain/interview/machine.py`,
unit-tested with no graph in sight. That is slice S7 in
[workflow.md](../workflow.md), and it lands before any audio exists.

| From | Predicate | To |
| --- | --- | --- |
| `load_or_init` | `phase == intro and turn_count == 0` | `greet` |
| `load_or_init` | otherwise (checkpoint found) | `record_answer` |
| `record_answer` | `turn_count >= max_turns or elapsed_sec >= max_duration_sec` | `finalize` (`end_reason='budget_exhausted'`) |
| `record_answer` | else | `assess_answer` |
| `assess_answer` | `(is_vague or contradicts_cv) and followup_depth < max_followups` | `ask_followup` |
| `assess_answer` | else | `mark_covered` |
| `mark_covered` | `phase == cv_probe and probing_topics` | `probe_cv` |
| `mark_covered` | `uncovered criteria exist and budget allows another topic` | `next_criterion` |
| `mark_covered` | else | `wrap_up` |
| `ask_followup` | `followup_depth >= max_followups` (guard on re-entry) | `next_criterion` |

**`max_followups` is the guard that stops an interrogation loop.** Without it, a
candidate who answers vaguely three times in a row gets probed until the turn
budget dies, and the remaining criteria are never assessed at all — producing a
scorecard full of `not_assessed` on a candidate who was simply nervous. Two
follow-ups per criterion, then move on and let the score reflect what was
actually established.

**Budget is checked in `record_answer`, before `assess_answer`.** Checking it
after would spend an LLM call to assess an answer the graph is about to abandon.
Checking it before asking (rather than before recording) would discard an answer
the candidate already gave, which is worse than going one turn over.

### Barge-in is not a node

It is a transport event. `services/voice_pipeline` cancels the playback queue,
the TTS requests in flight and the LLM stream, and calls
`mark_interrupted(turn_id, truncated_at_ms)`; the session service rewrites the
last interviewer message in graph state to the text that was actually played.
The graph never learns that an interruption happened — it only ever sees the
question the candidate really heard. See
[sequences.md](sequences.md#3-live-interview-turn-with-barge-in) for why storing
the full generated text would make the transcript, and therefore every evidence
quote, wrong.

### Checkpoint and retry

- **Checkpoint after every node.** The expensive thing is an LLM call, not a
  Postgres write; the write is what makes a crash cost one node instead of one
  interview.
- **Retries are per node, with the adapter owning the backoff.** A transient LLM
  failure in `next_criterion` retries that node; nothing the candidate said is
  re-processed.
- **`assess_answer` returns structured output.** A malformed response is a
  parse error the node can retry on its own. If assessment fails repeatedly, the
  graph degrades to `mark_covered` rather than stalling the interview: a missed
  follow-up is recoverable, a hung interview room is not.
- **No human interrupt in this graph.** Nobody is standing by during a live
  interview. The human gate belongs to grading.

---

## Graph 2 — grading and verification

### Persisted state

`graphs/grading/state.py`, checkpointed under `grading_runs.thread_id`.

| Field | Type | Why |
| --- | --- | --- |
| `grading_run_id`, `session_id`, `rubric_id` | `uuid` | Identity |
| `transcript` | `list[Turn]` | `(turn_id, speaker, text, start_ms, end_ms)` — the verification corpus |
| `transcript_checksum` | `str` | Part of the idempotency key; proves the transcript did not move under the run |
| `criteria_queue` | `list[uuid]` | Remaining work. Shrinks as the loop progresses — this is what makes a resume cheap |
| `scores` | `dict[uuid, CriterionScore]` | Completed criteria, with evidence attached |
| `prompt_version`, `llm_model`, `temperature`, `seed` | — | Reproducibility; written to the run row |
| `needs_review_ids` | `list[uuid]` | Drives the human interrupt |
| `human_decision` | `ReviewDecision \| None` | Filled on resume after the interrupt |

### Topology

```mermaid
stateDiagram-v2
    direction TB
    [*] --> load_transcript

    load_transcript: <b>load_transcript</b><br/>Final turns + checksum.<br/>Fails fast if checksum moved
    plan: <b>plan</b><br/>Build criteria_queue from the<br/>pinned rubric version
    select_evidence: <b>select_evidence</b><br/>Candidate turns relevant to<br/>this criterion
    ground: <b>ground</b><br/>Hybrid retrieval + rerank over<br/>job spec and reference docs
    score_criterion: <b>score_criterion</b><br/>LLM, temperature 0, structured out:<br/>score + verdict + quotes
    verify_quotes: <b>verify_quotes</b><br/>Re-locate each quote in the<br/>stored transcript. Code, not prompt.
    persist_criterion: <b>persist_criterion</b><br/>criterion_scores + evidence rows.<br/>Pop the queue.
    aggregate: <b>aggregate</b><br/>Weighted total, run_highlights<br/>(each tied to a score), recommendation
    human_review: <b>human_review</b><br/>interrupt(). Graph pauses;<br/>checkpoint holds everything.
    apply_decision: <b>apply_decision</b><br/>Record the decision, set stage
    complete: <b>complete</b><br/>status='succeeded'

    load_transcript --> plan
    plan --> select_evidence: queue not empty
    plan --> aggregate: queue empty
    select_evidence --> ground
    ground --> score_criterion
    score_criterion --> verify_quotes
    verify_quotes --> persist_criterion
    persist_criterion --> select_evidence: criteria remain
    persist_criterion --> aggregate: queue empty

    aggregate --> human_review: borderline or any needs_review
    aggregate --> complete: confident
    human_review --> apply_decision: recruiter responded
    apply_decision --> complete
    complete --> [*]

    note right of verify_quotes
        No quote survives verification
        -> verdict = not_assessed,
           needs_review = true.
        A fabricated quote is not a
        low score, it is no data.
    end note
    note right of human_review
        LangGraph interrupt. The worker
        can be restarted, redeployed or
        killed; the pending review lives
        in the checkpoint, not in RAM.
    end note
```

### Conditional edges

| From | Predicate | To |
| --- | --- | --- |
| `load_transcript` | `checksum != grading_runs.transcript_checksum` | fail the run (the transcript changed; this run is stale) |
| `plan` / `persist_criterion` | `criteria_queue` non-empty | `select_evidence` |
| `plan` / `persist_criterion` | empty | `aggregate` |
| `verify_quotes` | at least one quote `verified_exact` or `verified_fuzzy` | `persist_criterion` with evidence |
| `verify_quotes` | zero quotes survived | `persist_criterion` with `verdict='not_assessed'`, `needs_review=true` |
| `aggregate` | `pass_threshold - margin <= overall <= pass_threshold + margin` or `any(needs_review)` | `human_review` |
| `aggregate` | else | `complete` |

### Why the criterion loop is a loop and not a fan-out

One LLM call per criterion, sequentially, instead of one call scoring the whole
rubric or N parallel calls:

- **Against one big call:** a single response scoring eight criteria is one
  retry unit. A parse failure on criterion eight re-runs all eight and can
  change the first seven, which destroys the consistency number the evaluation
  report has to publish.
- **Against parallel fan-out:** the gateway allows 4 concurrent calls per
  service for the whole project, and live interviews draw from the same `llm`
  pool ([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
  Eight parallel grading calls would either queue behind each other anyway or
  take slots a live turn needs, to buy wall-clock time nobody is waiting for —
  grading is async by definition — and they would cost the per-criterion
  checkpoint that makes a crash cheap. Sequential with `criteria_queue` shrinking means a worker
  killed after criterion five resumes at criterion six.

The cost is honest: grading a rubric takes as long as the sum of its calls.
Nothing in the product is waiting on it.

### Determinism, and its limit

`temperature=0`, a fixed `seed`, a pinned `prompt_version`, a pinned rubric
version, and a `transcript_checksum` that must still match. Every input to a
score is therefore recorded.

This does not make a hosted LLM bit-for-bit reproducible — it is not, across
provider-side model updates, and claiming otherwise on a defense would be wrong.
`llm_model` records the model the response names, not the alias that was
requested: the gateway serves `glm-5.3-flash` as `glm-5.2-private`
([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)),
so a swap behind the name at least shows up in the data.
What it makes possible is the measurement the brief actually asks for: run the
same transcript N times and report the variance in scores and quote citations.
The graded property is a *measured* consistency number with every variable
pinned, not a promise of determinism. The fake LLM adapter is bit-for-bit
reproducible, which is what the test suite asserts on.

### Idempotency, end to end

Three independent mechanisms, because this is the requirement most easily
claimed and least often held:

1. **`grading_runs.idempotency_key` unique index** — `hash(session_id, rubric_id,
   transcript_checksum, prompt_version)`. A retried ARQ job collides on insert
   and returns the existing run.
2. **Partial unique index on `(session_id) WHERE status IN ('queued','running')`**
   — two different keys cannot both be in flight for one session.
3. **`persist_criterion` is upsert on `(grading_run_id, criterion_id)`** — a node
   retried after a partial write does not duplicate a score row.

See [erd.md](erd.md#constraints-that-carry-product-requirements) for the DDL.

---

## Where the two graphs meet

They do not share state, and that is deliberate.

```mermaid
flowchart LR
    subgraph live["Live interview — API process, latency-bound"]
        ig["interview graph<br/>thread_id = sessions.thread_id"]
    end
    subgraph async["Grading — worker process, throughput-bound"]
        gg["grading graph<br/>thread_id = grading_runs.thread_id"]
    end
    turns[("interview_turns<br/>+ MinIO audio")]
    hr(["Recruiter"])

    ig -->|"finalize writes turns,<br/>then enqueues one job"| turns
    turns -->|"the only input"| gg
    gg -->|"interrupt on borderline"| hr
    hr -->|"resume(thread_id, decision)"| gg

    classDef g fill:#0b5fff,stroke:#06327d,color:#fff
    classDef s fill:#2d9d78,stroke:#176b50,color:#fff
    classDef p fill:#1f6feb,stroke:#0b3d91,color:#fff
    class ig,gg g
    class turns s
    class hr p
```

The handoff is `interview_turns` plus the audio in MinIO — committed rows, not a
shared checkpoint. The interview graph's state is a conversation; the grading
graph's state is an evaluation of a finished artifact. Sharing a thread would
mean a grading retry could reach conversation state that no longer has a
candidate attached to it, and a crash during grading would sit in the same
checkpoint as a live interview room.
