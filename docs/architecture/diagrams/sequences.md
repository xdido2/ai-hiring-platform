# Sequence diagrams

The four flows the brief names — CV ingestion, a live interview turn with
barge-in, disconnect and resume, and post-interview grading with the recruiter
approval gate — plus session start, which the brief does not name but which
carries three requirements nothing else shows: the device check, consent before
any capture (`FR-C-07`), and admission control ahead of the first write
(`EC-C-01`).

Rule carried from [code-layout.md](../code-layout.md): an arrow that skips a
layer means the diagram or the tree is wrong. `ws → services → graph → adapters`,
never `ws → adapters/llm`. Every AI call lands on one external participant, the
Zehnmind AI gateway
([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md));
the arrow's label names the adapter that made it, and every such call first takes
a slot from `adapters/gateway/limiter` in its pool (`stt`, `tts`, or `llm` for the
LLM, embeddings and reranking), at the caller's priority (live turn, then the
recruiter assistant, then the worker).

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
    participant E as adapters/embeddings
    participant Z as Zehnmind AI gateway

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
    E->>Z: POST /v1/embeddings — many chunks in one call<br/>(llm pool, worker priority)
    Note over E,Z: While an interview is live the worker holds<br/>at most one llm slot, so a re-embed never<br/>starves a live turn of the LLM
    Z-->>E: 1024-dim vectors (BGE-M3)
    E-->>W: vectors
    W->>PG: UPDATE document_chunks SET embedding,<br/>embedding_model='zehnmind:zehn-embed', embedding_version
    W->>PG: UPDATE documents SET status='indexed', indexed_at=now()

    W->>Z: adapters/llm: extract structured CV profile<br/>(sanitized text as DATA, delimited, json_schema)
    Z-->>W: skills, roles, dates
    W->>PG: UPDATE applications SET cv_profile
    W->>PG: SELECT job spec + reference chunks<br/>(hybrid search, rerank on the gateway)
    W->>Z: adapters/llm: compare CV profile vs job requirements<br/>→ tailored probing topics
    Z-->>W: probing_topics, cv_match_score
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

**Embedding is a network call now, and it is the least urgent one in the
system** ([ADR-0013](../decisions/0013-hosted-embeddings-and-reranking.md)). It
shares the gateway's `llm` pool — 4 concurrent calls for the whole project —
with every live interview's LLM, so it goes out in batches, at the lowest
priority, and a CV uploaded while the gateway is down stays `indexing` and is
retried rather than failed. Before any of this runs, the worker re-embeds a
fixed canary sentence at start-up and compares it with the committed fixture;
if the model behind `zehn-embed` changed, embedding stops instead of mixing two
models in one index.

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
    participant Z as Zehnmind AI gateway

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
        Note over C,API: Consent is an explicit act on this screen.<br/>Nothing above this line captured audio.<br/>The text must name third-party processing:<br/>audio goes to Zehnmind for transcription<br/>(ADR-0011, ADR-0012).

        opt Provider credentials missing or rejected (EC-S-10)
            API-->>C: 503 before any slot is taken
            Note over API: Fail here, not three turns in.<br/>A candidate stopped at the door keeps<br/>their invite, one stopped mid-interview<br/>has lost the session.
        end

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
                    opt Acknowledgement clips not cached for this voice
                        S->>Z: adapters/tts: synthesize the acknowledgement clips<br/>("Tushunarli.", "Yaxshi.") in the session's voice
                        Z-->>S: audio, cached per voice
                        Note over S,Z: In the background, the first question does<br/>not wait for it. Paid once per voice, so a clip<br/>costs nothing at turn time (ADR-0012)
                    end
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

**What consent now has to say, since ADR-0011.** Hosted STT means the
candidate's voice is processed by a third party, so "you are being recorded" is
no longer the whole disclosure — the screen has to say that audio is sent to
**Zehnmind** for transcription (the provider is named since
[ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)),
and `Q-08` has to be answered (retention, training-on-data, residency) before a
real person is recorded at all (`Q-02`). The provider's own guide asks the same:
no one else's personal data without their agreement. The column does not change;
the sentence above it does.

**Why the cap is still here even though memory is no longer the reason.** The
number used to come from [constraints.md](../constraints.md) — two concurrent
interviews was what Whisper's resident memory allowed. With speech hosted, the
bound is the gateway: **4 concurrent calls per service for the whole project**
(`NFR-05`), plus the spend ceiling (`NFR-19`). A live turn holds at most one
LLM slot and one TTS slot, and briefly two STT slots while a chunk and the tail
overlap; two sessions, the worker's one slot and the recruiter assistant fit
inside 4, and a third session would not at the moments that matter. So the
default stays 2 and its justification changed (ADR-0012). Worth saying plainly
at a defense: the cap was not removed when its original justification was,
because the second justification was always there.

---

## 3. Live interview turn, with barge-in

The hot path. Everything in [spike-voice-latency.md](../spike-voice-latency.md)
is measuring this diagram. The gateway takes audio only as whole files and
returns speech only as whole files, so the turn is built from **pause-bounded
chunks going up** and **one sentence at a time coming down**
([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).

```mermaid
sequenceDiagram
    autonumber
    actor C as Candidate (browser)
    participant WS as api/ws/interview.py
    participant VP as services/voice_pipeline
    participant VAD as adapters/vad (Silero, in-process)
    participant S as services/interview_session
    participant G as graphs/interview (LangGraph)
    participant CK as Checkpointer (Postgres)
    participant L as adapters/gateway/limiter (Redis)
    participant Z as Zehnmind AI gateway
    participant PG as Postgres
    participant MinIO

    Note over C,WS: Socket already open and authenticated<br/>by invite token, session status='active'

    C->>WS: audio frames (Opus, 20 ms)
    WS->>VP: decode → 16 kHz mono PCM
    VP->>VAD: frames
    VAD-->>VP: speech started
    VP-->>WS: event: listening
    WS-->>C: event: listening

    loop while the candidate speaks
        C->>WS: audio frames
        WS->>VP: PCM frames
        VP->>VAD: frames
        VP->>MinIO: append to turn audio segment
        opt domain/interview/chunking: pause ≥ ~250 ms and chunk ≥ 2 s, or chunk = 25 s
            VP->>L: acquire(stt, priority=live)
            L-->>VP: slot
            VP->>Z: adapters/stt: upload chunk n<br/>(language, prompt = job vocabulary<br/>+ last sentence of chunk n-1)
            Note over VP,Z: In the background: the candidate keeps<br/>talking while chunk n is transcribed
            Z-->>VP: words with timings + probabilities
            VP->>L: release(stt)
            opt Upload fails (EC-S-11)
                VP->>Z: retry chunk n once, same bytes
                Note over VP,Z: A second failure leaves a marked gap in<br/>the turn. A gap that matters becomes a<br/>repeat request, not the end of the interview
            end
        end
    end

    Note over VP,Z: The chunk pause (~250 ms) is shorter than the<br/>end-of-turn window, so the tail chunk is already<br/>uploading while the window is still running
    VAD-->>VP: end of turn (window elapsed, NFR-03: 300-800 ms)
    Z-->>VP: tail chunk transcript
    Note over VP: Only what is left of the tail's transcription<br/>sits on the critical path: stage 2, STT tail
    VP->>VP: join chunks in order, offset word timings<br/>by each chunk's start → one turn transcript

    opt Acknowledgement clip enabled
        VP-->>WS: cached clip ("Tushunarli.")
        WS-->>C: audio — TTFA (acknowledgement)
    end

    VP->>S: submit_candidate_turn(session_id, transcript, start_ms, end_ms)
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

    G->>Z: adapters/llm: next question (stream=true, llm pool, live)
    Z-->>G: first tokens (SSE)
    G->>CK: persist state (phase, turn_count, covered)
    G-->>S: reply token stream + criterion_id
    S-->>VP: reply token stream

    VP->>VP: domain/interview/sentences: first sentence end
    VP->>Z: adapters/tts: synthesize sentence 1 (PCM, session voice)
    Z-->>VP: whole audio for sentence 1
    VP->>WS: audio
    WS-->>C: audio — <b>TTFA measured here</b> (first content sentence)

    par Remaining sentences
        Z-->>G: rest of the reply (SSE)
        VP->>Z: adapters/tts: synthesize sentence 2..n as each one completes
        Z-->>VP: audio per sentence
        VP->>WS: playback queue
        WS-->>C: audio
    and Candidate may interrupt
        C->>WS: audio frames while the interviewer is speaking
        WS->>VP: inbound frames
        VP->>VAD: frames
        VAD-->>VP: barge-in detected
        VP->>VP: cancel three things: the playback queue,<br/>the TTS requests in flight, the LLM stream
        VP-->>WS: event: playback_cancelled
        WS-->>C: event: playback_cancelled (client clears its queue)
        VP->>S: mark_interrupted(turn_id, truncated_at_ms)
        S->>CK: rewrite the interviewer turn to the text<br/>actually heard, up to truncated_at_ms
    end

    S->>MinIO: close the turn audio segment
    S->>PG: INSERT interview_turns (both turns, ms offsets,<br/>stt_tail_ms, llm_ttft_ms, tts_first_sentence_ms)
```

**What gets written to history on barge-in, and why it matters.** If the
interviewer was cut off after 1.4 s of a 6 s question, the candidate answered a
*different question* from the one that was generated. Storing the full generated
text would make the transcript a lie, and the grading graph would then score an
answer against a question that was never asked — and quote it as evidence. So
the stored interviewer turn is truncated to what was actually played, with
`was_interrupted` and `truncated_at_ms` recorded. This is the single most
important detail in this diagram and it is invisible in the happy path.

**Why barge-in cancels three things, not one.** Stopping playback is what the
candidate hears, and it happens locally inside `NFR-02`'s 300 ms. Cancelling the
TTS requests in flight and the LLM stream is what the project pays for: every
sentence synthesized and every token generated after the candidate started
talking is spend nobody will hear, and it holds gateway slots another session
may need.

**Why state is loaded from the checkpoint on every turn instead of being held in
the socket handler.** It costs one query per turn, which is nothing against the
latency budget, and it buys the property that no process holds unique state.
Any API instance can serve the next turn; a restart mid-interview loses nothing.
`services/voice_pipeline` holds only the current turn's chunks and sentence
queue — work in flight, never conversation state.

**Where the latency numbers in the evaluation report come from.** `stt_tail_ms`,
`llm_ttft_ms` and `tts_first_sentence_ms` are columns on `interview_turns`
([erd.md](erd.md)), written on the path drawn here. The report is a query, not a
separate instrumentation exercise. All three include a network leg to the
gateway, so each column is partly a measurement of the provider — which is the
honest reading of `NFR-01` and has to be said out loud when the numbers are
presented. When the acknowledgement clip plays, TTFA is reported twice — to the
clip and to the first content sentence — so a filler cannot hide a slow
pipeline.

**Why the VAD, not the gateway, decides where the audio is cut.** Three reasons:
latency, money and fairness. Latency: the gateway transcribes whole files, and
its time grows with the file (0.58 s for 3 s of audio, 1.6 s for 18 s, 16 s for
83 s), so an answer uploaded whole after the candidate stops puts all of that on
the critical path. Cut at pauses, most of it happens while they are still
talking, and the tail chunk starts at the ~250 ms mark, inside the end-of-turn
window. Money: only speech is uploaded, never the silence, the thinking pauses or
the interviewer's own playback, and the 2 s chunk minimum bounds the per-chunk
round-up to whole billed seconds (`NFR-19`). Fairness: the end of a turn is a
*product* parameter (`NFR-03`). If something else decided it, the silence window
would stop being tunable, and `FAIR-10` — slower speakers cut off by the clock —
would be someone else's default.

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
    Note over WS: services/voice_pipeline closes the open chunk,<br/>lets uploads in flight finish and cancels any<br/>synthesis. A half-given answer is kept as a turn<br/>marked incomplete (EC-N-01)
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
The text is in `interview_turns`, so re-synthesis avoids a dependency on the turn
audio segment having been closed before the crash — which is exactly the thing
that may not have happened. Since ADR-0011 it is no longer free: it is one
gateway TTS call per sentence of the question, paid on every resume. Replaying
the stored audio would be cheaper and is the obvious optimization if resumes turn
out to be common, but it trades a reliable path for a cheaper one, and a resume
is already the unhappy path.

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
    participant MinIO
    participant G as graphs/grading (LangGraph)
    participant R as Retrieval (hybrid + rerank)
    participant Z as Zehnmind AI gateway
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
        W->>MinIO: read the turn's audio segment
        W->>Z: adapters/stt: the whole turn in one upload,<br/>job vocabulary in prompt (stt pool, worker)
        Z-->>W: transcript with word timings
        Note over W,Z: The gateway has one STT model, so there is no<br/>better tier to ask for. What this adds is context:<br/>the live path saw the turn as separate chunks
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
            R->>Z: adapters/embeddings: embed the claim
            Z-->>R: 1024-dim vector
            R->>PG: hybrid search (pgvector + full text)
            R->>Z: adapters/reranker: rerank the hits
            Z-->>R: 0-1 relevance per hit
            R-->>G: reranked grounding chunks above the cut-off
            G->>Z: adapters/llm: score this criterion (json_schema,<br/>temperature 0, seed, prompt_version)<br/>Return verdict + rationale + quotes
            Z-->>G: verdict, rationale, candidate quotes, model that answered
            G->>G: <b>verify every quote</b> against stored turn text,<br/>both apostrophe-folded (domain/text/normalize)
            alt Exact or fuzzy match found
                G->>G: evidence(verification, turn_id, start_ms, end_ms)
            else No match — the model invented the quote
                G->>G: drop the quote. If none survive →<br/>verdict='not_assessed', needs_review=true
            end
            G->>PG: checkpoint after each criterion
        end

        G->>G: weighted total, recommendation
        G->>PG: BEGIN<br/>INSERT criterion_scores + evidence<br/>UPDATE grading_runs (scores, summary)<br/>assert: every assessed score has >= 1 evidence row<br/>COMMIT

        alt Borderline, or any criterion needs_review
            G->>PG: UPDATE grading_runs SET status='awaiting_review'
            G->>PG: UPDATE applications SET stage='pending_review'
            G-->>W: interrupt — graph pauses, checkpoint persisted
            Note over G,PG: LangGraph interrupt. The worker can restart,<br/>the pending review survives in the checkpoint.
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
quote and hear something else. It is also where the live path's one trade-off is
paid back: chunks were cut for latency, and a low-confidence turn is
re-transcribed whole, with the full context the chunks did not have.

**Quotes are compared after apostrophe folding, not raw.** The STT writes the
Uzbek `ʻ` as an ASCII `'` and can split `Oʻzingiz` into two words; the LLM mixes
both forms when it quotes. Without folding `ʻ ʼ ' ‘ ’` into one form on both
sides, a correct Uzbek quote would fail `verified_exact` for typography alone
(`FR-E-06`, `A-11`).

**Why the recruiter decision is a row and the stage is a column.**
`applications.stage` is the current state the pipeline board reads;
`review_decisions` is append-only history of who decided what and why. One
answers "where is this candidate", the other answers "who advanced them, and on
what grounds" — which is the question an audit actually asks.
