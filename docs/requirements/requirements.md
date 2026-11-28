# Requirements

Numbered so a diagram, an ADR, a test or a review comment can cite one line.
Every row has an acceptance criterion that is observable — a test asserts it, a
measurement produces it, or a demo shows it. A row without one would be a wish,
not a requirement.

**Priority** — `M` must (the product is not the product without it), `S` should
(planned, droppable under deadline pressure with the loss stated), `C` could
(stretch goal from the brief §9).

**Verified by** — `unit`, `integration`, `e2e`, `authz` (authorization test),
`eval` (evaluation set), `measure` (recorded measurement), `demo` (shown in the
walkthrough), `review` (design review; no automated check possible).

**Amended 2026-11-27.** Hosted STT and TTS were confirmed
([ADR-0011](../architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)),
and the same day the provider was named and measured: one gateway, Zehnmind,
for every AI call, with no streaming STT or TTS ([ADR-0012](../architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)), and with embeddings and
reranking hosted as well ([ADR-0013](../architecture/decisions/0013-hosted-embeddings-and-reranking.md)). No requirement was dropped. These rows changed
what they oblige: `FR-C-07` (consent names the processor), `FR-D-02`, `NFR-01`
(now at risk), `NFR-03`, `NFR-05`, `NFR-10`, `NFR-16`, `NFR-17` and `NFR-19`.
Each is marked where it stands.

## A. Identity, roles and access

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-A-01 | M | Three roles: `recruiter`, `hiring_manager`, `candidate`; every route authorizes by role | A candidate token on any recruiter route returns 403 | authz |
| FR-A-02 | M | Candidate access is scoped to their own application | Candidate A requesting B's session, scorecard or recording gets 404, not 403 | authz |
| FR-A-03 | M | The candidate router carries its guard at router level, so a new endpoint cannot forget it | A test enumerates candidate routes and asserts the guard dependency on each | unit |
| FR-A-04 | M | Recruiters authenticate with a password (argon2id, hashed); candidates never have a password — invite token only | Taking an interview requires no account; recruiter login issues a short-lived token | integration |
| FR-A-05 | S | `hiring_manager` is read-only on jobs, rubrics and documents, and may record review decisions | Hiring manager editing a job gets 403; posting a review decision succeeds | authz |
| FR-A-06 | M | Candidate-facing responses are built from candidate-only schemas that structurally cannot carry rubric, score or note fields | A schema test asserts the exact field set of every candidate response | unit |

## B. Jobs, rubrics and knowledge

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-B-01 | M | Job lifecycle `draft → open ⇄ paused → closed` as in [domain-study.md](domain-study.md) §4.1 | Any transition not on the diagram returns 409 | integration |
| FR-B-02 | M | A job can only be published with an `active` rubric whose criterion weights sum to 1 | Publishing without a rubric → 409; weights `0.3/0.3/0.3` rejected with the sum named | integration |
| FR-B-03 | M | Rubrics are versioned; editing one that has been interviewed against creates a new version | After an edit, a completed session still resolves to the rubric version used at interview time | integration |
| FR-B-04 | M | At most one `active` rubric per job, enforced in the database | Two concurrent activations: one succeeds, one 409 | integration |
| FR-B-05 | M | Criteria have a kind (`required_skill`, `must_check_topic`, `red_flag`), a weight, and interviewer guidance text | A created rubric round-trips all four fields | integration |
| FR-B-06 | M | Interview budget is per job: max duration, max candidate turns, language, mode | A session refuses to exceed either ceiling | integration |
| FR-B-07 | S | The turn budget must be at least the number of `required_skill` + `must_check_topic` criteria | Publishing a job whose budget cannot cover its criteria is rejected, naming the shortfall | integration |
| FR-B-08 | M | Documents upload as PDF, DOCX or TXT with a kind and a trust level | A disallowed type returns 415; the stored object is retrievable by key; trust level is persisted | integration |
| FR-B-09 | M | Ingestion is parse → sanitize → chunk → embed → index, idempotent by content checksum | Uploading the same file twice leaves one indexed document and an unchanged chunk count | integration |
| FR-B-10 | M | Document status is observable, and a parse failure surfaces a human-readable reason | A corrupt PDF ends in `failed` with a message, never a 500 | integration |
| FR-B-11 | M | Retrieval is hybrid (vector + keyword) with reranking | Recall@k reported with and without reranking | eval |
| FR-B-12 | M | Grading-time retrieval draws only from `trusted` documents | A claim planted in a resume cannot be retrieved as reference support | integration |

## C. Candidate intake and invites

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-C-01 | M | A candidate applies by uploading a CV; the application starts at `applied` | Application row created with `source = self_apply` | integration |
| FR-C-02 | C | Recruiters import candidates in bulk | Imported applications carry `source = bulk_import` | integration |
| FR-C-03 | M | The CV is parsed and compared against the job requirements and reference material; tailored probe topics are stored on the application | Probe topics are visible to the recruiter and present in the session's interview context | integration |
| FR-C-04 | M | An invite is single-purpose, bound to one application, expiring and revocable | An invite cannot open another application; revoked → 410; expired → 410 | authz |
| FR-C-05 | M | An invite token is not a session credential: opening the invite exchanges it for a session-scoped one | The invite token alone cannot drive the interview WebSocket | authz |
| FR-C-06 | M | A candidate sees only the public job description, their own interview and their own status | Schema and authorization tests, per FR-A-02 and FR-A-06 | authz |
| FR-C-07 | M | A device check precedes the session, and starting requires explicit consent to being recorded **and to the recording being transcribed by a named third-party provider** | No audio is captured before consent is persisted with a timestamp; the consent text names the processing and the processor — Zehnmind, since ADR-0012 — and the test asserts the text is present on the screen that captures it | e2e |

## D. Live interview

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-D-01 | M | The interview runs in the browser over one WebSocket, with server-driven turn taking | A full interview completes over a single socket | e2e |
| FR-D-02 | M | Candidate speech is segmented by local VAD into pause-bounded chunks, uploaded to the hosted STT while the candidate is still talking, and joined into one turn transcript; the interviewer speaks via sentence-level hosted TTS (ADR-0012) | Spoken turns appear as `interview_turns` with transcripts, word timings and `stt_model` recorded as `provider:model` | e2e |
| FR-D-03 | M | Phases follow [domain-study.md](domain-study.md) §6, and every must-check criterion gets at least one question unless the budget runs out | A completed interview covers each criterion or marks it `not_assessed` with the budget as the reason | integration |
| FR-D-04 | M | Follow-ups trigger on vague, contradictory or off-target answers, bounded by a per-criterion cap | A deliberately vague answer produces exactly one follow-up when the cap is 1 | unit |
| FR-D-05 | M | Barge-in: candidate speech during playback stops the interviewer and records the utterance as truncated | Playback stops within NFR-02; the truncated turn is stored with what was actually spoken | integration |
| FR-D-06 | M | Rejoining inside the grace window resumes at the same phase, criterion and turn index, with history intact | Kill the browser mid-interview, rejoin: no question repeated, none skipped | e2e |
| FR-D-07 | M | An active session survives an API or worker restart; conversation state lives in the LangGraph checkpoint and is never duplicated in application tables | Restart the API mid-interview: at most the in-flight turn is lost | integration |
| FR-D-08 | M | Per-turn audio is stored as labelled segments; the session recording is finalized in the background with an observable `recording_status` | After a session, `recording_status` reaches `ready` and the file plays | e2e |
| FR-D-09 | M | Turns carry `start_ms`/`end_ms` offsets from session start | Every evidence quote resolves to a playable offset after the recording is re-encoded | integration |
| FR-D-10 | M | Budget exhaustion routes to `wrap_up` and ends with `session_end_reason = budget_exhausted` | The interview never cuts off mid-sentence | integration |
| FR-D-11 | M | The candidate may ask to stop; the session ends with `candidate_left` and nothing is scored as failure | Stage returns to the recruiter's hands, no automatic rejection | integration |
| FR-D-12 | M | Text mode is first-class (`interview_mode = text`), usable end-to-end | A full interview completes by typing, with the same state machine | e2e |
| FR-D-13 | M | Live sessions are capped by configuration; over the cap the candidate is told to retry and the invite stays valid | Over-cap start returns a retry message, creates no session row, and does not consume the invite | integration |
| FR-D-14 | M | Every entry in [interview-edge-cases.md](interview-edge-cases.md) behaves as specified | Every `EC-` row describing server-side behaviour has a test; browser-only rows are shown in the walkthrough | unit/integration |

## E. Grading, evidence and reproducibility

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-E-01 | M | Grading runs asynchronously once a session reaches a terminal status | A completed session produces a queued run without blocking the candidate | integration |
| FR-E-02 | M | One run per (session, rubric, transcript checksum, prompt version); retries resume from the checkpoint and never double-write | Enqueue the same job three times: one run, one set of scores | integration |
| FR-E-03 | M | Every criterion receives a verdict, including `not_assessed` when it was never covered | A short interview still produces a complete scorecard | integration |
| FR-E-04 | M | Technical claims are checked against trusted reference material via retrieval + reranking | A claim contradicting the reference guide is reflected in the rationale | eval |
| FR-E-05 | M | Every score, strength and concern links to at least one evidence row; `not_assessed` is the only exemption | A run that cannot produce evidence fails loudly instead of publishing an unsupported score | integration |
| FR-E-06 | M | Each quote is matched back to its stored source and marked `verified_exact`, `verified_fuzzy` or `unverified` | An invented quote is marked `unverified` and cannot support a verdict other than `not_assessed`; it forces `needs_review` | unit |
| FR-E-07 | M | The model emits a verdict, never a number. The numeric score is a fixed function of the verdict; the overall score is the weighted sum with `not_assessed` renormalized | Given a fixed set of verdicts, the totals are computed identically every time, with no model call | unit |
| FR-E-08 | M | Low confidence, a triggered `red_flag`, or an `unverified` quote sets `needs_review` and routes to the human interrupt | Such a run stops at `awaiting_review` and does not advance the application | integration |
| FR-E-09 | M | Reproducible: temperature 0, pinned model id, versioned prompt, recorded seed and transcript checksum | Re-grading the same transcript reproduces verdicts to NFR-15 | eval |
| FR-E-10 | M | A failed run shows its reason and is retryable without touching the database by hand | Forcing a provider error leaves a `failed` run with a message and a working retry | integration |
| FR-E-11 | M | Resume text enters grading only as quoted material, never as instructions | The injection corpus in [security-boundaries.md](security-boundaries.md) §5 changes no verdict | integration |

## F. Human decision gate and audit

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-F-01 | M | Reaching `shortlisted` or `rejected` requires a recorded `review_decisions` row with actor and reason | No code path writes a terminal stage without one | integration |
| FR-F-02 | M | A recruiter can override any verdict and the recommendation; the AI original stays visible | The scorecard shows both the AI verdict and the override, with who and why | e2e |
| FR-F-03 | M | Runs flagged `needs_review` or `borderline` wait in `awaiting_review` and never auto-advance | Such a run leaves the application in `pending_review` indefinitely | integration |
| FR-F-04 | M | Audit log covers job lifecycle, rubric activation, invite issue and revoke, session abort, score override, stage change, recording access | Each action writes exactly one append-only entry | integration |
| FR-F-05 | M | Audit entries are immutable and carry actor, action, target, timestamp and reason | No endpoint updates or deletes an audit row | review |
| FR-F-06 | S | A past decision is reconstructable: rubric version, transcript, scores, evidence, decision, actor | One query path returns all six for a rejected candidate | integration |

## G. Comparison and the recruiter assistant

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-G-01 | M | Pipeline view per job, filterable by stage, rankable by weighted score | 150 applications paginate and sort without a client-side full load | demo |
| FR-G-02 | M | Side-by-side comparison of candidates on the same rubric version | Comparing across rubric versions is blocked or explicitly labelled as not comparable | integration |
| FR-G-03 | M | Scorecard shows criterion, verdict, rationale and evidence quotes, each quote clickable to its audio offset | Clicking a quote seeks the recording to that moment | e2e |
| FR-G-04 | M | Playback is synced to the transcript: it scrolls with audio, clicking a line seeks | Shown in the walkthrough | demo |
| FR-G-05 | M | The assistant answers cross-candidate questions grounded in transcripts and CVs, and every claim carries a citation | An answer with no citable source says so instead of answering | eval |
| FR-G-06 | C | Assistant voice mode (STT in, TTS out) over the same grounding | Spoken question returns a spoken, cited answer | demo |
| FR-G-07 | M | The assistant is scoped to what the asking recruiter may see | A question phrased to pull another job's candidates returns nothing from it | authz |

## H. Operations

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| FR-H-01 | M | The whole stack boots on one host with `docker compose up` | Clean clone to working app with documented commands only | demo |
| FR-H-02 | M | `GET /health/live` and `GET /health/ready`, with readiness reported per dependency | Stopping Postgres turns readiness red and liveness stays green | integration |
| FR-H-03 | M | Migrations run as a gated one-shot step before the API starts; `downgrade base` reverses cleanly | `upgrade head` from empty, then `downgrade base`, both clean; autogenerate on unchanged models is empty | integration |
| FR-H-04 | M | The test suite passes with no paid AI calls | Every provider interface has a fake or recorded fixture; CI runs with no keys present | integration |
| FR-H-05 | M | Structured logs correlate request, session and turn, and record per-turn stage timings | A single turn's timing breakdown is reconstructable from logs | review |
| FR-H-06 | S | Metrics for turn latency stages, retrieval latency, grading duration and queue depth | A latency regression is visible without reading logs | measure |

## Non-functional requirements

Numbers are targets for this host, to be replaced by measurements where marked.
Where the target and the measurement disagree, the measurement wins and the
requirement is restated — not quietly dropped.

| ID | P | Requirement | Acceptance criterion | Verified by |
| --- | --- | --- | --- | --- |
| NFR-01 | M | Turn latency (TTFA) p50 ≤ 1.5 s, p95 ≤ 3.0 s on the dev host | Measured over ≥10 turns, reported per stage **and per side of the network**, since three of five stages are a provider's (ADR-0011). **At risk:** ADR-0012 estimates 1.4-2.2 s with pause-chunked STT and sentence-level TTS, so latency hiding (an acknowledgement clip pre-synthesized at session start) is mandatory, not optional. When an acknowledgement plays, TTFA is reported twice — to the acknowledgement and to the first content sentence — so a filler cannot hide a slow pipeline | measure |
| NFR-02 | M | Barge-in stops interviewer playback within 300 ms of detected speech onset | Measured in the voice path | measure |
| NFR-03 | M | The end-of-turn window is configurable (300-800 ms), default set by the spike. The chunk pause (~250 ms) and the minimum chunk length (~2 s) that drive pause-chunked STT are separate settings, also set by the spike (ADR-0012) | Three config fields exist; each chosen default is justified by the measurement | measure |
| NFR-04 | S | A grading run for a 20-minute interview finishes within 3 min p95 | Measured on the eval set | measure |
| NFR-05 | M | Concurrent live sessions are hard-capped; over-cap requests are rejected cleanly | No partial session rows, no orphaned locks, invite preserved. The default was 2 because of local model memory; it **stays 2**, now justified by the gateway's limit of 4 concurrent calls per service per project, shared by every key (ADR-0012). A Redis-backed limiter per pool (`stt`, `tts`, `llm`, with embeddings and reranking drawing from `llm`) rations the slots with priority live > assistant > worker, and the worker holds at most one `llm` slot while any session is live | integration |
| NFR-06 | M | Resume grace window default 120 s, configurable; inside it the full state is restored | Per FR-D-06 | e2e |
| NFR-07 | M | A restart loses at most the in-flight turn | Kill `-9` the API mid-interview, rejoin, continue | integration |
| NFR-08 | M | Queue delivery is at-least-once, so every consumer is idempotent by key | A redelivered job writes nothing twice | integration |
| NFR-09 | M | Upload limits are enforced on bytes actually read (10 MB CV, 25 MB reference doc) | An oversized upload aborts mid-stream with 413, with no object written | integration |
| NFR-10 | M | No secret in the repository; the one gateway key (`ZEHN_API_KEY`, ADR-0012) comes from the environment and reaches only the API and the worker, never the SPA; outbound provider payloads are logged with content redacted, and audio is never logged — only object keys, byte counts and the gateway's `X-Request-Id` | A grep of the history finds no key; logs contain no transcript text, no audio and no key material | review |
| NFR-11 | M | Passwords argon2id; access tokens short-lived; invite tokens ≥ 128 bits of entropy from a CSPRNG | Reviewed, plus a test that two invites never collide and tokens are not sequential | unit |
| NFR-12 | M | Recordings and documents are served only through authorized, expiring URLs; no bucket is public | Fetching an object key without authorization fails | authz |
| NFR-13 | M | Grading input is text only: rubric, transcript, trusted chunks. No audio features (pitch, accent, speech rate) and no demographic attributes reach the scorer | The scorer's input contract is asserted field by field in a test | unit |
| NFR-14 | M | STT accuracy is measured per offered language, and a language whose accuracy is unacceptable is not offered in voice mode | WER per language published in the report; the decision follows the number | eval |
| NFR-15 | M | Repeated grading of one transcript reproduces ≥ 95% of criterion verdicts identically | Variance measured over ≥ 5 runs on the eval set and reported | eval |
| NFR-16 | M | Recall@k is measured with and without reranking, and the shipped configuration is the one the number justifies. Since ADR-0013 both models are hosted (`zehn-embed`, BGE-M3; `zehn-rerank`, Qwen3-Reranker-4B), so "without reranking" means not making the rerank call | Reported in the evaluation write-up, with the rerank cut-off chosen from the eval set | eval |
| NFR-17 | M | The whole stack fits the ~4.5 GB working budget on the dev host | Measured RSS per container published against the estimates in [../architecture/constraints.md](../architecture/constraints.md). Since ADR-0013 the only model the system holds is Silero VAD in the API; the worker loads none | measure |
| NFR-18 | M | All timestamps are `timestamptz`; audio positions are integer milliseconds from session start | Schema review plus a test that a re-encoded recording keeps quotes clickable | unit |
| NFR-19 | S | Per-interview provider spend is bounded and logged across **every** gateway capability: LLM tokens, STT billed seconds, TTS characters, embedding and rerank tokens | STT is counted from the gateway's `usage.seconds`, which rounds each chunk up to a whole second, not from audio length (ADR-0012). A configured ceiling aborts an interview path rather than spending past it; a ceiling covering only the LLM does not satisfy this row. The ceiling values wait on pricing (`Q-16`) | integration |
| NFR-20 | M | The repository documents setup such that a reviewer reproduces the demo from a clean clone | A second machine, or a clean container, follows the README to a working stack | demo |

## Out of scope

Stated so that absence reads as a decision rather than an omission.

| Not building | Why |
| --- | --- |
| Calendar scheduling and availability negotiation | The async invite link removes the problem instead of solving it ([domain-study.md](domain-study.md) §1) |
| Later interview rounds, offers, ATS integration | The product is the first-round screen |
| Outbound email and webhook notifications | Brief stretch goal; the invite link can be delivered by hand for the demo |
| Multi-tenant organizations | Single pool, one hiring team ([../architecture/diagrams/erd.md](../architecture/diagrams/erd.md)) |
| Speaker diarization, speaker profiles, voice cloning, face recognition | Speaker identity is structural in the protocol; diarizing it is work the architecture does not need ([../architecture/constraints.md](../architecture/constraints.md)). The gateway offers all four, and the key can reach them; voiceprints and face data are biometric data with their own consent and fairness questions, and none of them solves a problem this product has (ADR-0012) |
| Local LLM serving | Does not fit 8 GB without CUDA ([../architecture/constraints.md](../architecture/constraints.md)) |
| Local STT/TTS inference (faster-whisper, Piper), local embedder and reranker | Hosted APIs were confirmed for both on 2026-11-27, and the accuracy a 4.5 GB budget allows is a fairness ceiling, not an engineering preference ([ADR-0011](../architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)). The retrieval models followed the same day ([ADR-0013](../architecture/decisions/0013-hosted-embeddings-and-reranking.md)). Still implementable behind the same adapters if provider data terms fail |
| Offline operation of the voice interview and of document indexing | Every AI call is now a network call, embedding included. The test suite stays offline via fakes (`FR-H-04`); the product does not |
| Anti-cheat and voice-consistency checks | Brief stretch goal; carries its own fairness risk ([fairness-risks.md](fairness-risks.md) `FAIR-22`) |
| Mobile applications | Browser only |
| Candidate-facing feedback reports | A product decision with legal weight that this project is not positioned to make (`Q-09`) |

## Traceability — brief to requirements

| Brief section | Requirements |
| --- | --- |
| §2.1 Job, rubric & knowledge management | FR-A-01…06, FR-B-01…12 |
| §2.2 Live voice screening interview | FR-C-04…07, FR-D-01…14, NFR-01…03, NFR-05…07 |
| §2.3 Quote-verified scoring & human gate | FR-E-01…11, FR-F-01…06, NFR-13, NFR-15 |
| §2.4 Recruiter comparison & voice assistant | FR-G-01…07 |
| §5 Checkpoint & crash resilience | FR-D-06, FR-D-07, FR-E-02, NFR-06…08 |
| §5 Fairness & grounded grading | FR-E-05…07, FR-E-11, NFR-13, [fairness-risks.md](fairness-risks.md) |
| §5 Concurrency & rate limits | FR-D-13, FR-E-02, NFR-05, NFR-08 |
| §5 Security & access control | FR-A-01…06, FR-C-04…06, NFR-10…12, [security-boundaries.md](security-boundaries.md) |
| §5 Reproducible local stack | FR-H-01…03, NFR-17, NFR-20 |
| §6 Verification & quality bar | FR-H-04, NFR-14…16, FR-D-14 |
| §9 Stretch goals | FR-C-02, FR-G-06 (both `C`), plus the two deferred in **Out of scope** |

Coverage is deliberate: every `M` row above maps to a brief requirement, and
every brief requirement maps to at least one `M` row. The rows carrying the most
design weight — and therefore the ones to attack first at a review — are
FR-D-06, FR-D-07, FR-E-02, FR-E-06 and FR-F-01.
