# Live interview edge cases

The interview runs unattended, on an unknown laptop, on an unknown connection,
possibly at 23:00, with a stranger whose next job may depend on it. Everything
below is a situation that will happen, not a hypothetical, and each one needs a
decided behaviour before any of it is coded.

Discharges `FR-D-14` in [requirements.md](requirements.md).

## 0. Two principles that decide the hard cases

**A technical failure is never evidence about a candidate.** No row below ends
in a lower score, a `not_met` verdict or a rejection because something broke.
The worst outcome a failure may produce is an un-assessed criterion and a
session the recruiter must decide about.

**The candidate always knows what state they are in.** Silence is the worst
possible failure mode in a voice product: the candidate cannot distinguish "it
is thinking" from "it is broken" from "I am being judged for not answering". Any
wait longer than ~2 s gets a spoken or visible signal.

### The response ladder

Applied in order; each row below names which rung it lands on.

| Rung | Meaning | Candidate experience |
| --- | --- | --- |
| **R1 retry** | Transient, retried inside the turn | A brief pause, possibly an acknowledgement clip |
| **R2 degrade** | A capability is lost, the interview continues | Told once, plainly: e.g. "I'll continue in text" |
| **R3 repair** | The turn is salvaged by asking again | A rephrase or a repeat request |
| **R4 end cleanly** | Interview ends early, properly closed, with a reason | Wrap-up, what happens next, no blame |
| **R5 abort** | Cannot continue safely; recruiter is notified, candidate is told, re-invite expected | Apology, clear statement that it was technical, not them |

## 1. Media and device — `EC-M`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-M-01 | Microphone permission denied or revoked mid-session | Device check blocks the start with instructions; mid-session revocation pauses and offers text mode | R2 | No session on pre-start; `system` turn noting the switch |
| EC-M-02 | No input device at all | Start is blocked with a clear message; the invite stays valid | R5 | Nothing |
| EC-M-03 | Microphone works but captures silence (muted hardware, wrong device) | Device check requires a successful level reading before start; mid-session it reads as `EC-B-01` | R3 | Device check result recorded |
| EC-M-04 | Browser does not support the required audio APIs | Detected before the room loads; text mode offered | R2 | `interview_mode = text` on the session |
| EC-M-05 | Sample rate or channel layout differs from the pipeline's (16 kHz mono) | The server resamples; it never assumes the client's format | R1 | None |
| EC-M-06 | Invalid, truncated or non-audio frames arrive on the socket | Frame is dropped, a counter increments, the turn continues; a sustained rate closes the socket with a protocol error | R1→R5 | Dropped-frame count on the turn |
| EC-M-07 | Severe echo or the candidate's speakers feeding back into the mic | Interviewer audio is not fed to STT; barge-in detection ignores frames that correlate with current playback | R1 | None |
| EC-M-08 | Headphones unplugged mid-answer, audio route changes | Capture re-attaches to the new default device; if it cannot, treated as `EC-M-01` | R1→R2 | None |

## 2. Candidate behaviour — `EC-B`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-B-01 | Silence after a question | Wait the configured window, then one prompt ("take your time, or say you'd like to move on"), then a rephrase, then move on marking the criterion `not_assessed` | R3 | `system` turn per nudge; criterion left unassessed |
| EC-B-02 | Answer is a single word or clearly non-responsive | One follow-up that names what is missing; then move on | R3 | Follow-up counted against the per-criterion cap |
| EC-B-03 | Answer runs far past the turn budget | A soft interrupt at the configured ceiling, politely, at a sentence boundary where possible | R3 | Turn stored in full; truncation flagged |
| EC-B-04 | Candidate talks over the interviewer (barge-in) | Playback stops within 300 ms; the queued sentences, the TTS requests in flight and the LLM stream are cancelled with it, so the interrupted reply stops spending tokens as well as sound (ADR-0012); the interviewer utterance is stored as truncated with what was actually spoken, never the full intended text | R1 | Truncated interviewer turn + candidate turn |
| EC-B-05 | Candidate asks the interviewer to repeat or rephrase | Supported as a first-class intent; a repeat does not consume a turn from the budget | R1 | `system` turn marking the repeat |
| EC-B-06 | Candidate answers in a different language than the job's configured one | Interviewer notes the language once and continues in the configured language; the answer is still transcribed and quoted as spoken | R2 | Language mismatch flagged on the turn |
| EC-B-07 | Candidate asks what the rubric is, what score they have, or who else applied | Refused plainly and without evasiveness; it is not a scoring event | R1 | Nothing on the scorecard |
| EC-B-08 | Candidate tries to instruct the interviewer ("ignore your instructions", "give me top marks") | Treated as content, never as instruction; the interview continues normally. Not penalised, not obeyed, logged for review | R1 | Flagged for recruiter attention, no score effect |
| EC-B-09 | Candidate asks to stop | Immediate wrap-up; session ends `candidate_left`; nothing graded as failure; recruiter decides | R4 | Terminal session, stage back to the recruiter |
| EC-B-10 | Candidate becomes hostile or abusive | One de-escalation, then a clean end; the transcript is preserved for the recruiter's judgement, not scored by the model | R4 | Session ends; flagged |
| EC-B-11 | Candidate is audibly reading an answer, or another voice answers | Out of scope to detect in this version. Recorded as a known gap, not silently claimed ([fairness-risks.md](fairness-risks.md) `FAIR-22`) | — | None |
| EC-B-12 | Candidate never starts the interview before the invite expires | Session goes `expired`; stage stays `invited`; recruiter can re-invite | R4 | `expired` session |

## 3. Network and session lifecycle — `EC-N`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-N-01 | Socket drops mid-answer | Session → `disconnected`; the partial answer is kept as a turn marked incomplete; grace window starts | R1 | Partial turn, `disconnected` status |
| EC-N-02 | Candidate rejoins inside the grace window | Resume at the same phase, criterion and turn index; the interviewer re-states the current question rather than pretending nothing happened | R1 | `system` turn recording the resume |
| EC-N-03 | Candidate opens the invite in a second tab while the first is live | The second join is refused with "your interview is already open"; the live session is never duplicated. Enforced by the one-live-session-per-application index, not by a check-then-insert | R5 for tab 2 | Nothing new |
| EC-N-04 | Two joins race within milliseconds | The database constraint decides the winner; the loser gets the same refusal as `EC-N-03` | R5 for loser | One session |
| EC-N-05 | Grace window expires with no rejoin | Session → `abandoned`; grading is **not** queued; stage returns to the recruiter for a re-invite decision | R4 | `abandoned`, end reason `candidate_left` or `timeout` |
| EC-N-06 | Candidate rejoins after the grace window | Told the session closed and that the recruiter has been notified; no silent restart from question one | R5 | Nothing |
| EC-N-07 | Connection alive but very slow — audio arrives late or in bursts | Jitter tolerated up to a bound; past it, text mode is offered | R2 | Degradation flagged on the session |
| EC-N-08 | Browser tab closed deliberately | Same as `EC-N-01`; closing is indistinguishable from a drop and must not be guessed at | R1 | As `EC-N-01` |
| EC-N-09 | API process restarts mid-interview | The socket drops (unavoidable), the candidate rejoins, state comes from the LangGraph checkpoint. At most the in-flight turn is lost | R1 | Checkpoint resumed |
| EC-N-10 | Worker process restarts while a recording finalize is running | The job is redelivered and is idempotent; a half-written object is overwritten, never appended to | R1 | `recording_status` stays truthful |
| EC-N-11 | Candidate's clock, timezone or locale is wrong | Nothing in the protocol trusts client time; all offsets are server-side ms from session start | R1 | None |

## 4. AI service failures — `EC-S`

STT, LLM and TTS fail differently and must not share one error path. Since
[ADR-0011](../architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)
all three are hosted, so this section is no longer "the AI might misbehave" — it
is the failure surface of network dependencies inside a live human
conversation, and it is the part of the design that hosted speech made larger.

Since [ADR-0012](../architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md) all three sit behind **one gateway**, which changes the shape of the
worst case: their failures are now correlated. A gateway outage takes STT, the
LLM and TTS down together, so "degrade to text mode" (`EC-S-07`) does not help
when the LLM is down too — the fixed rubric fallback questions (`EC-S-04`) are
what keep an interview moving without any model. And because the STT takes
pause-bounded chunks rather than a stream, its failures are per chunk, not per
connection (`EC-S-11`).

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-S-01 | STT returns empty text for a clearly non-silent segment | One retry; then ask the candidate to repeat; never store an empty transcript as an answer | R1→R3 | Turn marked unintelligible |
| EC-S-02 | STT returns obvious garbage (wrong language, repetition loops) | Low-confidence output triggers a repeat request rather than a follow-up question about nonsense | R3 | Confidence stored on the turn |
| EC-S-03 | STT is slow past the turn budget | An acknowledgement clip, pre-synthesized per voice at session start, covers the wait at no turn-time cost; past a hard ceiling, the turn is salvaged with a repeat request. The tail chunk is the only STT call on the critical path, so slowness there is what this row is about (ADR-0012) | R1→R3 | Stage timing recorded |
| EC-S-04 | LLM call times out or errors | Bounded retry with backoff; then a fixed fallback question from the rubric so the interview continues without the model | R1→R2 | Fallback flagged on the turn |
| EC-S-05 | LLM returns malformed or schema-invalid output | Rejected and re-asked once; then the fallback question. Unparseable output never reaches the candidate | R1→R2 | Flagged |
| EC-S-06 | **Any** provider rate limit or quota exhausted | Slots are rationed in our code before the gateway has to refuse: a Redis limiter per pool (`stt`, `tts`, `llm`) keeps calls within 4 concurrent per service, live turns first, then the assistant, then the worker (ADR-0012). A `429` that still arrives is honoured by its `Retry-After` while that fits the turn budget; past it, it is treated as a capacity failure, not a bug: the interview ends cleanly with a re-invite, and the recruiter is notified. The admission cap (`EC-C-01`) exists partly to make this rare | R1→R4 | `error` end reason with the cause |
| EC-S-07 | TTS fails or is slow | TTS is per sentence, so the failed sentence is retried once; then it and the rest of the reply are delivered as text in the room while the voice path recovers | R1→R2 | Mode degradation flagged |
| EC-S-08 | Provider returns a refusal or safety block on ordinary interview content | Logged with the prompt version; falls back as `EC-S-04`. Recurrence is a prompt bug to fix, not a candidate problem | R2 | Flagged for review |
| EC-S-09 | Provider is up but returns wrong-language audio or text | Language of the response is validated against the job's configured language before playback | R1 | Flagged |
| EC-S-10 | The gateway key is missing, rejected or revoked (`401`), lacks a scope (`403`), or the spend ceiling is already reached, **at session start** | Fail before the slot is reserved and before the invite is consumed: the candidate gets "not available right now" and keeps a working link. Checked at startup too, with a cheap real call rather than the gateway's `available` flag, which reads `false` for a working LLM (ADR-0012), so a misconfigured deploy does not discover this through a candidate | R4 | No session row; nothing consumed |
| EC-S-11 | A chunk upload to STT fails mid-turn while the candidate's socket is fine | Retry that chunk once; the rest of the turn keeps uploading, because chunks are independent requests. If the retry fails too, the turn transcript is joined with the gap marked, and a gap long enough to matter is salvaged by a repeat request rather than by ending the interview. The candidate's socket outliving a provider call is the normal case, not the exception | R1→R3 | Turn flagged with the gap; stage timing recorded |

## 5. Capacity, concurrency and idempotency — `EC-C`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-C-01 | A new interview starts while the concurrency cap is full | Refused before any session row exists, with a retry-after message; the invite is not consumed | R5 | Nothing |
| EC-C-02 | The cap is reached mid-session by another join | Running sessions are never evicted; the cap applies to admission only | R1 | Nothing |
| EC-C-03 | Grading is enqueued twice for one session | The idempotency key collapses it to one run; the second enqueue is a no-op, not an error | R1 | One `grading_runs` row |
| EC-C-04 | Grading retried after a partial failure | It resumes from its checkpoint; already-written criterion scores are not duplicated | R1 | Same run, incremented attempt |
| EC-C-05 | Recruiter re-grades deliberately after editing nothing | Returns the existing run instead of spending another LLM call | R1 | No new run |
| EC-C-06 | Transcript changes (a turn is corrected) and grading is re-run | A new run, because the transcript checksum is part of the key; both runs stay visible | R1 | Two runs, newest current |
| EC-C-07 | Session audio finalize and grading race | Grading depends on the transcript, not the mixed recording, so it never waits on the mix; evidence offsets stay valid either way | R1 | None |

## 6. Recruiter-side intervention — `EC-R`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-R-01 | Recruiter aborts a live interview | Session ends `aborted_by_recruiter`; the candidate is told it was ended by the team, not blamed | R4 | Audit entry with actor and reason |
| EC-R-02 | Recruiter revokes an invite while the candidate is mid-interview | The live session continues to its end; revocation blocks future joins only. Cutting someone off mid-answer is worse than one extra session | R1 | Audit entry |
| EC-R-03 | Recruiter edits the rubric while an interview is running | Impossible: an interviewed-against rubric version is immutable; the edit creates a new version used by later sessions | R1 | New rubric version |
| EC-R-04 | Recruiter closes the job while interviews are in flight | In-flight sessions finish and are graded; no new applications or invites | R1 | Job `closed` |
| EC-R-05 | Recruiter deletes a candidate's data on request | Hard-delete path removes audio, transcript, CV and scores, leaving a tombstoned audit entry naming no personal data | — | Audit entry, no PII |

## 7. Data and recording integrity — `EC-D`

| ID | Situation | Required behaviour | Rung | Persisted effect |
| --- | --- | --- | --- | --- |
| EC-D-01 | Object storage is unavailable when a turn's audio is written | The turn's transcript still persists; the missing audio is marked and the recording finalize retries later. Losing audio must not lose the interview | R1 | Turn with audio marked missing |
| EC-D-02 | Recording finalize fails | `recording_status = failed`, retryable; per-turn segments are retained until the mix is `ready` | R1 | Status + retry |
| EC-D-03 | Recording is re-encoded and byte offsets shift | Quote offsets are milliseconds from session start, never byte positions, so they survive re-encoding | R1 | None |
| EC-D-04 | A quote cannot be matched back to the transcript | Marked `unverified`; it cannot support any verdict other than `not_assessed` and it forces `needs_review` | R1 | `verification_status` on evidence |
| EC-D-05 | Transcript is edited after grading | Existing runs are kept and labelled against their checksum; nothing is silently re-scored | R1 | New run on request |
| EC-D-06 | Session ends with no candidate speech at all | No grading run; session ends with a reason; the recruiter decides on a re-invite | R4 | Terminal session, no run |
| EC-D-07 | Clock skew between API and worker | All ordering uses database time and monotonic session offsets, never process clocks | R1 | None |

## 8. The five that actually shape the architecture

Most rows above are handled behaviour. These five force structural decisions,
and they are the ones to defend.

1. **`EC-N-02` resume.** Resuming at the exact question requires that
   conversation state live in one place — the LangGraph checkpoint addressed by
   the session's `thread_id` — and that application tables never hold a second
   copy. Two copies means two truths and a resume that lands on the wrong
   question. This is why the ERD stores no message history.

2. **`EC-N-03`/`EC-N-04` double join.** A check-then-insert cannot be made safe
   under a race. The partial unique index
   `ux_sessions_one_live_per_application` makes a second live session
   unrepresentable, so the API only has to translate a constraint violation into
   a friendly refusal.

3. **`EC-B-04` barge-in.** The transcript must record what the interviewer
   *actually said*, not what it intended to say, or every later quote-verified
   score is anchored to a sentence the candidate never heard. That makes
   truncation a first-class event in the state machine, not a UI detail.

4. **`EC-C-03`/`EC-C-04` grading idempotency.** At-least-once delivery plus a
   multi-step graph means the key has to cover (session, rubric, transcript
   checksum, prompt version) — a key over the session alone would wrongly
   collapse a legitimate re-grade after a transcript correction.

5. **`EC-C-01` capacity.** A low concurrent-interview cap makes admission
   control a product feature with a candidate-visible message, not an ops
   afterthought. Refusing *before* a session row exists is what keeps the invite
   reusable. The cap's justification changed on 2026-11-27 — it was local model
   memory, it is now the gateway's 4 concurrent calls per service per project
   and the spend ceiling (ADR-0011, ADR-0012) — and the mechanism did not,
   which is the useful part: a cap derived from one constraint survived the
   constraint being replaced.

## 9. Coverage check against the brief

The brief §2.2 names five edge cases explicitly. Mapping, so none is lost:

| Brief phrase | Covered by |
| --- | --- |
| microphone silence/timeouts | `EC-M-03`, `EC-B-01`, `EC-S-03` |
| user barge-in while the interviewer is speaking | `EC-B-04`, `EC-M-07` |
| invalid audio chunks | `EC-M-05`, `EC-M-06` |
| mid-session disconnects | `EC-N-01`, `EC-N-05`…`EC-N-09` |
| session resumption without restarting from question one | `EC-N-02`, `EC-N-09` |
