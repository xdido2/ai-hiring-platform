# Sequence diagrams

The four flows the brief names — CV ingestion, a live interview turn with
barge-in, disconnect and resume, and post-interview grading with the recruiter
approval gate — plus session start, which the brief does not name but which
carries three requirements nothing else shows: the device check, consent before
any capture (`FR-C-07`), and admission control ahead of the first write
(`EC-C-01`).

Rule carried from [code-layout.md](../code-layout.md): an arrow that skips a
layer means the diagram or the tree is wrong. `ws → services → graph → adapters`,
never `ws → adapters/llm`.

---

## 1. CV ingestion

From upload to searchable chunks. Idempotent, and the point where
candidate-supplied text is defused before it can ever reach a prompt.

```mermaid
sequenceDiagram
    autonumber
    actor C as Candidate
    participant API as API (FastAPI)
    participant MinIO
    participant PG as Postgres
    participant Q as Redis (ARQ)
    participant W as Worker
    participant E as Embeddings adapter
    participant LLM as LLM provider

    C->>API: POST /candidate/applications (job_id, CV file)
    Note over API: max_body_size enforced on received bytes,<br/>not on Content-Length
    API->>API: sha256 of the uploaded bytes
    API->>PG: SELECT document WHERE (kind, job_id, checksum)
    alt Already ingested
        PG-->>API: existing document row
        API-->>C: 200 — same application, no re-ingest
    else New bytes
        API->>MinIO: PUT resumes/{uuid}.pdf
        API->>PG: BEGIN<br/>INSERT documents (status='uploaded', trust_level='untrusted')<br/>INSERT applications (stage='applied')<br/>COMMIT
        API->>Q: enqueue ingest_document(document_id)
        API-->>C: 202 Accepted — parsing
    end

    Q->>W: ingest_document(document_id)
    W->>PG: UPDATE documents SET status='parsing'
    W->>MinIO: GET object
    W->>W: Parse PDF/DOCX/TXT → raw text + page map
    W->>W: domain/documents/sanitation.py<br/>strip imperative instructions, role markers,<br/>zero-width and bidi characters
    Note over W: What was removed is written to<br/>documents.sanitation_report — auditable,<br/>not silently dropped
    W->>W: domain/documents/chunking.py<br/>section-aware chunks + page_from/page_to
    W->>PG: INSERT document_chunks (embedding NULL)<br/>UPDATE documents SET status='indexing'
    W->>E: embed(batch of chunk texts)
    E-->>W: 768-dim vectors
    W->>PG: UPDATE document_chunks SET embedding, embedding_model, embedding_version
    W->>PG: UPDATE documents SET status='indexed', indexed_at=now()

    W->>LLM: Extract structured CV profile<br/>(sanitized text as DATA, delimited)
    LLM-->>W: skills, roles, dates
    W->>PG: UPDATE applications SET cv_profile
    W->>PG: SELECT job spec + reference chunks (hybrid search)
    W->>LLM: Compare CV profile vs job requirements<br/>→ tailored probing topics
    LLM-->>W: probing_topics, cv_match_score
    W->>PG: UPDATE applications SET probing_topics, cv_match_score
    Note over W,PG: Interview invite is a separate recruiter action,<br/>so a bad parse never auto-invites
```

**The three things this diagram is making a claim about.**

*Idempotency is a checksum lookup before the write, backed by a unique index.*
The index is what actually holds under a double-submit; the `SELECT` only avoids
the common case cheaply. Re-uploading the same CV does not produce a second
corpus.

*Sanitation happens once, at ingest, before the text is persisted as a chunk.*
Not at prompt-assembly time. If the defused text is what lands in
`document_chunks.content`, then every later reader — grading, retrieval, the
recruiter assistant — is safe by construction, and there is no code path that
forgot to sanitize. The original bytes stay in MinIO for audit.

*The CV text enters the LLM as delimited data with `trust_level='untrusted'`
attached, never as instructions.* Combined with the sanitation step this is two
independent layers, which is the right number for the one surface where an
attacker controls the input and the output decides whether they get hired.

---

## 2. Session start: device check, consent, admission control

Everything that has to be true before the first audio frame. Three gates, in a
specific order, and the order is the whole content of this diagram.

```mermaid
sequenceDiagram
    autonumber
    actor C as Candidate (browser)
    participant API as api/candidate
    participant S as services/interview_session
    participant R as Redis
    participant PG as Postgres

    C->>API: GET /candidate/interview?token=...
    API->>S: resolve_invite(token)
    S->>PG: SELECT invite BY token_hash
    alt Expired, revoked, already consumed, or wrong candidate
        S-->>API: reject
        API-->>C: 403 with the reason
    else Valid
        S-->>API: job, language, mode, duration
        API-->>C: pre-flight screen

        Note over C: Device check runs in the browser:<br/>microphone permission, input level,<br/>playback. No capture is stored.
        alt Microphone unavailable (EC-M-01)
            C->>C: offer text mode
        end

        C->>API: POST /candidate/sessions<br/>{token, consent: true, mode}
        Note over C,API: Consent is an explicit act on this screen.<br/>Nothing above this line captured audio.

        rect rgb(245, 245, 245)
            Note over S,R: Admission control, BEFORE any write
            S->>R: INCR live_interviews (slot reservation)
            alt Cap already full (EC-C-01)
                R-->>S: over limit
                S->>R: DECR live_interviews
                S-->>API: 503 retry-after
                API-->>C: "All interview slots are busy, try again in N min"
                Note over PG: No session row was inserted.<br/>The invite stays unconsumed, so the<br/>candidate loses nothing by being refused.
            else Slot reserved
                R-->>S: ok
                S->>PG: INSERT interview_sessions<br/>(status='pending', consent_at=now(),<br/>mode, effective_mode=mode, rubric_id, thread_id,<br/>budget snapshots)
                Note over PG: ck_consent_before_capture: the row cannot<br/>leave 'pending' without consent_at.<br/>Partial UNIQUE (application) refuses a second<br/>live session even if the slot check raced.
                alt Insert rejected by the partial unique index
                    PG-->>S: conflict
                    S->>R: DECR live_interviews
                    S-->>API: 409 — an interview is already live
                else Inserted
                    S->>PG: UPDATE invite SET consumed_at=now()
                    S-->>API: session id + ws url
                    API-->>C: 201
                    C->>API: WS connect
                    API->>PG: UPDATE sessions SET status='active',<br/>started_at=now()
                    Note over C,API: Only now may a frame be captured.
                end
            end
        end
    end
```

**Why the slot is reserved before the insert.** `EC-C-01` requires that an
interview refused for capacity leaves no session row and does not consume the
invite. The natural implementation does the opposite — insert, then check, then
roll back — and a rollback that races with a crash leaves a `pending` session
holding a slot nobody will ever release. Reserving in Redis first means the
failure mode is a leaked counter, which a TTL and the reaper job already fix,
rather than a phantom interview the candidate cannot restart.

**Two mechanisms for one rule, again.** The Redis counter is fast and
approximate; the partial unique index on `interview_sessions (application_id)`
is slow and correct. The counter stops the common case before any write; the
index is what makes a genuine race impossible. Neither alone is enough: a
counter can drift after a crash, and an index cannot express "at most two
interviews across all candidates".

**Why consent is a column and not a checkbox event.** `FR-C-07` asks that no
audio be captured before consent is persisted. A consent recorded only in a log
line cannot be joined to the recording it authorizes, and
`ck_consent_before_capture` would have nothing to check. With `consent_at` on
the session, a recorded interview with no consent is not a bug to detect — it
is a row the database refuses to store.

---

## 3. Live interview turn, with barge-in

The hot path. Everything in [spike-voice-latency.md](../spike-voice-latency.md)
is measuring this diagram.

```mermaid
sequenceDiagram
    autonumber
    actor C as Candidate (browser)
    participant WS as api/ws/interview.py
    participant S as services/interview_session
    participant G as graphs/interview (LangGraph)
    participant CK as Checkpointer (Postgres)
    participant SP as Speech process
    participant LLM as LLM provider
    participant PG as Postgres
    participant MinIO

    Note over C,WS: Socket already open and authenticated<br/>by invite token; session status='active'

    C->>WS: audio frames (Opus, 20 ms)
    WS->>SP: decode → 16 kHz mono PCM → VAD
    SP-->>WS: speech started
    WS-->>C: event: listening

    loop while candidate speaks
        C->>WS: audio frames
        WS->>SP: frames
        WS->>MinIO: append to turn audio segment
    end

    SP-->>WS: end of speech (silence window elapsed)
    Note over SP: The silence window (300-800 ms) is the<br/>first term in the latency budget and is a<br/>tuned parameter, not a fixed cost
    WS->>SP: transcribe(utterance)
    SP-->>WS: transcript + confidence

    WS->>S: submit_candidate_turn(session_id, transcript, start_ms, end_ms)
    S->>CK: load checkpoint by thread_id
    CK-->>S: interview state (phase, covered criteria, budget)
    S->>G: invoke(state + candidate turn)

    G->>G: record turn → check budget → decide next move
    alt Budget exhausted
        G->>G: route to wrap_up
    else Answer vague or contradicts the CV
        G->>G: route to follow_up on the same criterion
    else Criterion covered
        G->>G: pick next uncovered criterion by weight
    end

    G->>LLM: generate next question (streaming)
    LLM-->>G: first sentence
    G->>CK: persist state (phase, turn_count, covered)
    G-->>S: question text + criterion_id
    S->>WS: question

    WS->>SP: synthesize(first sentence)
    SP-->>WS: first audio chunk
    WS-->>C: audio chunk — <b>TTFA measured here</b>
    Note over WS,SP: TTS starts on the first sentence while<br/>the rest still streams from the LLM

    par Remaining speech streams out
        LLM-->>G: rest of the question
        G->>SP: synthesize(remainder)
        SP-->>WS: audio chunks
        WS-->>C: audio chunks
    and Candidate may interrupt
        C->>WS: audio frames while interviewer is speaking
        WS->>SP: VAD on inbound frames
        SP-->>WS: barge-in detected
        WS->>WS: cancel TTS stream, drop queued chunks
        WS-->>C: event: playback_cancelled (client clears its queue)
        WS->>S: mark_interrupted(turn_id, truncated_at_ms)
        S->>CK: rewrite the interviewer turn to the text<br/>actually heard, up to truncated_at_ms
    end

    S->>MinIO: finalize turn audio segment
    S->>PG: INSERT interview_turns (both turns, ms offsets, latencies)
```

**What gets written to history on barge-in, and why it matters.** If the
interviewer was cut off after 1.4 s of a 6 s question, the candidate answered a
*different question* from the one that was generated. Storing the full generated
text would make the transcript a lie, and the grading graph would then score an
answer against a question that was never asked — and quote it as evidence. So
the stored interviewer turn is truncated to what was actually played, with
`was_interrupted` and `truncated_at_ms` recorded. This is the single most
important detail in this diagram and it is invisible in the happy path.

**Why state is loaded from the checkpoint on every turn instead of being held in
the socket handler.** It costs one query per turn, which is nothing against the
latency budget, and it buys the property that no process holds unique state.
Any API instance can serve the next turn; a restart mid-interview loses nothing.

**Where the latency numbers in the evaluation report come from.** `stt_latency_ms`,
`llm_ttft_ms` and `tts_first_chunk_ms` are columns on `interview_turns`
([erd.md](erd.md)), written on the path drawn here. The report is a query, not a
separate instrumentation exercise.

---

## 4. Disconnect and resume

The brief asks for clean rejoin. This diagram exists to show that nothing
special happens — which is the point.

```mermaid
sequenceDiagram
    autonumber
    actor C as Candidate
    participant WS as WS endpoint
    participant S as services/interview_session
    participant R as Redis
    participant CK as Checkpointer (Postgres)
    participant PG as Postgres
    participant W as Worker (reaper)

    Note over C,WS: Mid-interview. Browser crashes,<br/>tab closes, or the network drops.

    C--xWS: socket closed
    WS->>S: on_disconnect(session_id)
    S->>PG: UPDATE interview_sessions<br/>SET status='disconnected', last_activity_at=now()
    S->>R: release session lock
    Note over S,CK: The checkpoint is untouched.<br/>The socket held no state, so losing it<br/>destroyed nothing.

    rect rgb(245, 245, 245)
        Note over C: Candidate reopens the invite link
        C->>WS: WS connect (invite token)
        WS->>S: resume_or_start(invite_token)
        S->>PG: SELECT invite BY token_hash<br/>→ application → live session
        alt Expired, revoked, or wrong candidate
            S-->>WS: reject
            WS--xC: close 4403
        else Live session exists
            S->>R: SET lock session:{id} NX EX 30
            alt Lock already held (second tab / double click)
                R-->>S: nil
                S-->>WS: reject — already active elsewhere
                WS--xC: close 4409
            else Lock acquired
                S->>PG: UPDATE sessions SET status='active',<br/>reconnect_count = reconnect_count + 1
                S->>CK: load checkpoint by thread_id
                CK-->>S: phase, covered criteria, turn_count, elapsed_sec
                S->>PG: SELECT interview_turns ORDER BY turn_index
                S-->>WS: state + transcript so far
                WS-->>C: event: resumed (transcript, phase, remaining budget)
                WS-->>C: re-synthesize the last interviewer question
                Note over C,WS: Resumes at the same question.<br/>No restart from question one.
            end
        end
    end

    rect rgb(245, 245, 245)
        Note over W: Candidate never comes back
        W->>PG: SELECT sessions WHERE status='disconnected'<br/>AND last_activity_at < now() - grace
        W->>PG: UPDATE sessions SET status='abandoned',<br/>end_reason='candidate_left', ended_at=now()
        W->>W: finalize whatever audio exists
        W->>PG: enqueue grading if enough turns were completed
    end
```

**Three distinct failure modes, three distinct answers.** A dropped socket is
recoverable and leaves the session `disconnected`. A second concurrent
connection is a conflict and is refused by a Redis lock plus the partial unique
index from [erd.md](erd.md) — two mechanisms because the lock is fast and the
index is correct. A candidate who never returns is a timeout, resolved by a
reaper job rather than by a session that stays `active` forever and holds a slot
in the concurrency cap.

**Why the last question is re-synthesized rather than replayed from storage.**
Simpler: the text is in `interview_turns`, TTS is local, and it avoids a
dependency on the turn audio segment having been finalized before the crash —
which is exactly the thing that may not have happened.

**Why `elapsed_sec` comes from the checkpoint and not from `now() - started_at`.**
A candidate who disconnects for ten minutes has not used ten minutes of
interview. Wall clock would silently consume their time budget.

---

## 5. Grading, verification and the recruiter approval gate

Async, idempotent, and it stops for a human when the model is not confident.

```mermaid
sequenceDiagram
    autonumber
    participant S as services/interview_session
    participant Q as Redis (ARQ)
    participant W as Worker
    participant PG as Postgres
    participant SP as Speech process
    participant MinIO
    participant G as graphs/grading (LangGraph)
    participant R as Retrieval (hybrid + rerank)
    participant LLM as LLM provider
    participant API as API (FastAPI)
    actor HR as Recruiter

    S->>PG: UPDATE sessions SET status='completed', end_reason
    S->>Q: enqueue finalize_and_grade(session_id)

    Q->>W: finalize_and_grade(session_id)
    W->>MinIO: read turn audio segments
    W->>W: FFmpeg — mix labelled segments into one recording
    Note over W: Segments were stored labelled by speaker,<br/>so nothing has to be diarized afterwards
    W->>MinIO: PUT recordings/{session}.ogg
    W->>PG: UPDATE sessions SET recording_object_key,<br/>recording_status='ready', recording_duration_ms

    opt Low-confidence candidate turns
        W->>SP: re-transcribe with the larger STT model
        SP-->>W: improved transcript
        W->>PG: UPDATE interview_turns SET text, stt_model
        Note over W,PG: Done before grading, never after:<br/>evidence quotes must match the final transcript
    end

    W->>W: transcript_checksum = sha256(ordered turn texts)
    W->>W: idempotency_key = hash(session, rubric,<br/>transcript_checksum, prompt_version)
    W->>PG: INSERT grading_runs (status='queued', idempotency_key)
    alt Unique violation — this exact work already exists
        PG-->>W: conflict
        W->>W: return existing run. No second scorecard.
    else Inserted
        W->>PG: UPDATE grading_runs SET status='running'
        W->>G: invoke(thread_id = grading run thread)

        loop for each rubric criterion
            G->>PG: SELECT turns relevant to this criterion
            G->>R: retrieve job spec / reference chunks for the claim
            R-->>G: reranked grounding chunks
            G->>LLM: score this criterion (temperature 0, seed, prompt_version)<br/>Return score + verdict + quotes
            LLM-->>G: score, rationale, candidate quotes
            G->>G: <b>verify every quote</b> against stored turn text
            alt Exact or fuzzy match found
                G->>G: evidence(verification, turn_id, start_ms, end_ms)
            else No match — the model invented the quote
                G->>G: drop the quote; if none survive →<br/>verdict='not_assessed', needs_review=true
            end
            G->>PG: checkpoint after each criterion
        end

        G->>G: weighted total, recommendation
        G->>PG: BEGIN<br/>INSERT criterion_scores + evidence<br/>UPDATE grading_runs (scores, summary)<br/>assert: every assessed score has >= 1 evidence row<br/>COMMIT

        alt Borderline, or any criterion needs_review
            G->>PG: UPDATE grading_runs SET status='awaiting_review'
            G->>PG: UPDATE applications SET stage='pending_review'
            G-->>W: interrupt — graph pauses, checkpoint persisted
            Note over G,PG: LangGraph interrupt. The worker can restart;<br/>the pending review survives in the checkpoint.
        else Confident
            G->>PG: UPDATE grading_runs SET status='succeeded'
            G->>PG: UPDATE applications SET stage='pending_review'
        end
    end

    HR->>API: GET /api/v1/applications/{id}/scorecard
    API->>PG: SELECT scores + evidence + turns
    PG-->>API: scores, quotes, ms offsets
    API->>MinIO: presigned GET recording
    API-->>HR: scorecard + playback URL
    Note over HR: Clicks a quote → player seeks to evidence.start_ms

    HR->>API: POST /api/v1/applications/{id}/decision (decision, reason)
    API->>PG: BEGIN<br/>INSERT review_decisions (previous_stage, new_stage, reason, reviewer)<br/>UPDATE applications SET stage<br/>COMMIT
    opt Graph was interrupted
        API->>G: resume(thread_id, human decision)
        G->>PG: UPDATE grading_runs SET status='succeeded'
    end
    API-->>HR: 200 — new stage
```

**The idempotency key is derived, not random, and that is the whole point.** A
retried worker job recomputes the same key and collides on the unique index, so
the retry is free instead of producing a duplicate scorecard. And because the
key includes `transcript_checksum` and `prompt_version`, a re-transcription or a
prompt change produces a *legitimately different* run rather than silently
overwriting the old one — the history of how a candidate was graded stays
intact.

**Quote verification is a code step, not a prompt instruction.** "Only cite real
quotes" in a prompt is a request. Re-locating each quote in the stored transcript
and recording `verified_exact` / `verified_fuzzy` / dropped is a check. A
criterion whose quotes all fail verification does not get a lower score — it
becomes `not_assessed` with `needs_review`, because a model that fabricated its
evidence has told us nothing about the candidate either way.

**Re-transcription happens before grading, never after.** If a better transcript
landed after scoring, every stored evidence quote and every millisecond offset
would point into text that no longer exists, and the recruiter would click a
quote and hear something else.

**Why the recruiter decision is a row and the stage is a column.**
`applications.stage` is the current state the pipeline board reads;
`review_decisions` is append-only history of who decided what and why. One
answers "where is this candidate", the other answers "who advanced them, and on
what grounds" — which is the question an audit actually asks.
