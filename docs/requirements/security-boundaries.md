# Security boundaries

Two populations share one application: recruiters, who see everything about
everyone, and candidates, who may see exactly one thing — their own interview.
The brief grades that separation, and it is also the boundary most likely to
leak, because both sides touch the same sessions, the same storage and the same
WebSocket.

## 1. Trust zones

```mermaid
flowchart TB
    subgraph Z0["Zone 0 — untrusted"]
        CB["Candidate browser<br/>no account, invite token only"]
        CV["Uploaded CV<br/>attacker-controlled content"]
    end
    subgraph Z1["Zone 1 — authenticated"]
        RB["Recruiter / hiring manager browser<br/>password + short-lived token"]
    end
    subgraph Z2["Zone 2 — edge"]
        PX["Reverse proxy<br/>TLS, rate limits, body caps"]
    end
    subgraph Z3["Zone 3 — application"]
        API["API + WS<br/>authn, authz, schemas"]
        WK["Workers<br/>ingestion, grading, finalize"]
    end
    subgraph Z4["Zone 4 — data"]
        PG[("PostgreSQL<br/>+ pgvector")]
        OS[("Object storage<br/>audio, documents")]
        RD[("Redis<br/>locks, queue")]
    end
    subgraph Z5["Zone 5 — third party: Zehnmind AI gateway, one key"]
        GW["LLM, STT, TTS, embeddings, reranking<br/>prompts, transcripts, question text,<br/>CV and document text,<br/><b>raw candidate audio</b>"]
        UNUSED["face, speaker profiles, voice cloning<br/>reachable by the key, never called"]
    end

    CB -->|"invite → session credential"| PX
    RB -->|"bearer token"| PX
    CV -.->|"uploaded bytes"| PX
    PX --> API
    API --> PG
    API --> OS
    API --> RD
    WK --> PG
    WK --> OS
    WK --> RD
    API --> GW
    WK --> GW
    GW ~~~ UNUSED
```

Five boundary rules, one per crossing that matters:

1. **Z0 → Z2.** Nothing from a candidate browser is trusted, including the
   invite token's claims. The token identifies an application; authority comes
   from the database row, never from the token body.
2. **CV content is Zone 0 even after it is stored.** Being inside the database
   does not promote it. It is tagged `trust_level = untrusted` and stays tagged
   for the life of the row.
3. **Z3 → Z4.** The application is the only writer. No browser ever receives a
   direct storage URL for a bucket it could enumerate; objects are reached
   through authorized, expiring URLs (`NFR-12`).
4. **Z3 → Z5.** Third-party providers receive interview content, which is PII.
   What is sent is minimized, logged with content redacted, and never includes
   keys or internal identifiers that are not needed (`NFR-10`).

   **Widened on 2026-11-27.** With hosted STT
   ([ADR-0011](../architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md))
   this crossing carries **raw candidate audio**, not just text. Voice is the
   highest-sensitivity item in §6, so the strongest statement the old design
   could make — "audio never leaves the host" — is gone, and what replaces it is
   weaker and contractual: minimization, a named processor, consent that says so
   (`FR-C-07`), and data terms that have to be read before a real person is
   recorded (`Q-08`, `Q-02`). This is the one place where the hosted-speech
   decision made the security posture worse rather than better, and it should be
   presented that way rather than as a footnote.

   **One counterparty since the same afternoon.** Every AI call goes to one
   gateway, Zehnmind ([ADR-0012](../architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)), so this crossing has one processor to name in the
   consent text and one set of data terms to read. It also carries more than it
   did: with hosted embeddings ([ADR-0013](../architecture/decisions/0013-hosted-embeddings-and-reranking.md)) whole CVs and reference documents cross
   it to be embedded, not just the chunks that reach a prompt. More data under
   the same terms, not a new processor.
5. **Candidate and recruiter paths do not share a router.** Separate routers
   with separate router-level guards, so a shared handler cannot be reached by
   both with a role check somewhere inside it (`FR-A-03`).

## 2. Who may do what

`R` read, `W` write, `—` denied (404 where existence itself is information).

| Resource | Recruiter | Hiring manager | Candidate (own) | Candidate (other) |
| --- | --- | --- | --- | --- |
| Job (internal view) | R/W | R | — | — |
| Job (public description) | R | R | R | R |
| Rubric, criteria, weights | R/W | R | **—** | — |
| Reference documents | R/W | R | — | — |
| Own CV | R | R | R/W (upload) | — |
| Other candidates' CVs | R | R | — | — |
| Application list for a job | R | R | — | — |
| Own application status | R/W | R | R (stage only) | — |
| Invite token | W (issue/revoke) | — | consume once | — |
| Live interview session | R (+ abort) | — | participate | — |
| Transcript | R | R | **—** | — |
| Session recording | R | R | **—** | — |
| Scorecard, verdicts, evidence | R/W (override) | R/W (decision) | **—** | — |
| Internal notes | R/W | R/W | — | — |
| Review decision | W | W | — | — |
| Audit log | R | R | — | — |
| Recruiter assistant | R/W | R | — | — |

Three entries deserve their reason stated:

- **Candidates cannot read their own transcript or recording.** Not an
  oversight: releasing the transcript releases the question set, which makes the
  screen trivially coachable for the next candidate at the same employer. It is
  a product decision with a cost, recorded as `Q-09`.
- **Candidates never see the rubric**, before, during or after. A rubric is the
  answer key.
- **Hiring managers may record decisions but not edit jobs or rubrics.** The
  person who defines the measure and the person who applies it are separated on
  purpose.

### The candidate's entire surface

Small enough to enumerate, which is the point — anything not on this list is
denied by the router-level guard, not by a per-handler check.

| Operation | Notes |
| --- | --- |
| Submit an application with a CV | Public job description only |
| Exchange an invite token for a session credential | Single use, scoped to one application |
| Read own stage | A stage label, nothing else |
| Device check | No persistence beyond a result |
| Record consent | Required before any capture |
| Open the interview WebSocket | Session-scoped credential |
| Send audio / text turns | Bounded by the session |
| Request repeat, rephrase, or to stop | First-class intents |

## 3. Attack catalogue

Written as attacker goals, because that is how the holes get found. `Control`
is what makes the attack fail; `Test` names the check that proves it.

### Candidate escalation

| ID | Goal | Vector | Control | Test |
| --- | --- | --- | --- | --- |
| SEC-01 | Read the rubric | Guess the recruiter endpoint; or find rubric fields in a candidate response | Router-level guard; candidate schemas structurally lack the fields (`FR-A-06`) | authz + schema field-set test |
| SEC-02 | Read another candidate's scorecard or recording | Substitute an id in a URL | Ownership checked against the authenticated principal; 404, not 403 | authz |
| SEC-03 | Enumerate applicants | Iterate sequential ids | UUID primary keys everywhere; no sequential identifier is exposed | review |
| SEC-04 | Reuse an invite after the interview | Replay a captured link | Single-use consumption; terminal session blocks re-entry (`EC-N-06`) | integration |
| SEC-05 | Take the interview twice to learn the questions | Open the invite in two tabs, or rejoin after finishing | One live session per application, enforced by a unique index (`EC-N-03`, `EC-N-04`) | integration, concurrent |
| SEC-06 | Interview as someone else | Forward the invite link | The invite authenticates the *application*, not the person — a known, accepted limitation, documented rather than claimed away (`Q-04`) | — |
| SEC-07 | Become a recruiter | Tamper with the role in a token | Tokens are signed; the role is read from the database row, not from the token body | unit |
| SEC-08 | Use a candidate credential on the recruiter WebSocket or the assistant | Connect with the session credential | Separate credential audiences; the assistant requires a recruiter principal (`FR-G-07`) | authz |
| SEC-09 | Keep a session alive forever to burn capacity | Hold the socket open, never answer | Idle timeouts, session duration ceiling, concurrency cap (`EC-C-01`, `FR-D-10`) | integration |
| SEC-10 | Learn whether a specific person applied | Probe for ids and read status codes | Uniform 404 for anything not owned; no existence oracle in error bodies | authz |

### Upload and content attacks

| ID | Goal | Vector | Control | Test |
| --- | --- | --- | --- | --- |
| SEC-11 | Exhaust memory or disk | A 2 GB "CV" | Limit enforced on bytes actually read, aborting mid-stream; `Content-Length` is never trusted (`NFR-09`) | integration |
| SEC-12 | Crash the parser | Malformed PDF, deep nesting, decompression bomb | Parse in the worker with bounded time and output size; a parse failure is a `failed` document, never a 500 (`FR-B-10`) | integration |
| SEC-13 | Execute code via document content | Office macros, embedded scripts | Text extraction only; no document is rendered or opened by an office application | review |
| SEC-14 | Reach internal services from the parser | Remote references in a document (external entities, remote images, URLs the parser fetches) | Parsers run with external fetching disabled; the ingestion worker has no need and no route to internal HTTP targets | review |
| SEC-15 | Store a file type that is served back dangerously | Upload HTML or SVG, get it served from the app origin | Allowlisted types; objects served with a non-renderable content type and a download disposition, never from the app origin | integration |
| SEC-16 | Poison retrieval | A CV stuffed with keywords to dominate reference search | Grading-time retrieval reads `trusted` documents only (`FR-B-12`); candidate content is quoted, never used as reference ground truth | integration |

### Prompt injection — treated in depth in §5

| ID | Goal | Vector | Control | Test |
| --- | --- | --- | --- | --- |
| SEC-17 | Make the grader award top marks | Instructions hidden in the CV (white text, metadata, footer) | §5 layers | injection corpus in the eval set |
| SEC-18 | Extract the rubric or the system prompt through the interviewer | Ask the AI interviewer directly, or instruct it to recite its instructions | Refusal is behavioural, but the structural control is that the interviewer's context contains criterion *guidance*, not the scoring key, and the candidate-visible channel carries speech only (`EC-B-07`) | integration |
| SEC-19 | Make the interviewer end the interview early with a pass | Spoken instructions mid-interview | Session termination is a server-side decision from the state machine; no model output can set a stage or a verdict (`EC-B-08`) | unit |
| SEC-20 | Inject through the recruiter assistant | A CV that manipulates an answer the recruiter reads | Assistant answers require citations resolving to a real source; untrusted chunks are labelled as candidate claims in its context | integration |

### Infrastructure and operations

| ID | Goal | Vector | Control | Test |
| --- | --- | --- | --- | --- |
| SEC-21 | Read audio straight from storage | Guess object keys; find a public bucket | No public bucket; access only through authorized, expiring URLs; keys are random, not derived from names (`NFR-12`) | authz |
| SEC-22 | Steal provider API keys | Keys in the repo, in logs, in a traceback, in an error returned to a client | Keys from environment only, never defaulted in code; redaction in logs and traces; a handler never echoes configuration (`NFR-10`) | review + history grep |
| SEC-23 | Brute-force recruiter login | Credential stuffing | Rate limits at the proxy and per account; argon2id; generic failure messages | integration |
| SEC-24 | Abuse the public application endpoint | Automated mass submissions | Per-IP and per-job rate limits, upload caps; the endpoint creates rows but consumes no AI budget | integration |
| SEC-25 | Run up provider spend | Many sessions, long answers, repeated grading | Concurrency cap, the per-pool gateway slot limiter (ADR-0012), per-interview spend ceiling (`NFR-19`), grading idempotency (`FR-E-02`) | integration |
| SEC-26 | Tamper with history to hide a decision | Update or delete audit rows | Append-only audit; no endpoint updates or deletes an entry (`FR-F-05`) | review |

## 4. Invite tokens

The one credential handed to an unauthenticated stranger, so its properties are
requirements rather than implementation details.

| Property | Requirement | Why |
| --- | --- | --- |
| Entropy | ≥ 128 bits from a CSPRNG (`NFR-11`) | It is the only thing between the internet and one interview |
| Scope | Exactly one application | An invite that can open "a session" is an invite that can open someone else's |
| Purpose | Opening an interview only | It is exchanged for a session credential; it is not itself usable on the WebSocket (`FR-C-05`) |
| Lifetime | Expiring, with the window configurable per job | An unexpiring link in an inbox is a permanent hole |
| Revocation | Immediate, server-side | A mis-sent invite must be killable |
| Consumption | Single use for starting; rejoin uses the session credential | Prevents the two-tab question entirely |
| Storage | Hashed at rest, like a password | A database read should not yield working invites |
| Transport | Never logged, never in a query string that lands in access logs | Proxy logs are the usual leak |
| Revoked mid-interview | The live session finishes; only new joins are blocked (`EC-R-02`) | Cutting someone off mid-answer is the worse failure |

## 5. Prompt-injection containment

The threat is concrete: a CV is attacker-controlled text that will be read by a
model whose output influences a hiring decision. It will be tried, both by
candidates who read a blog post about it and by automated CV-optimizing tools.

**The position:** injection is contained by architecture, not by detection.
Nothing below depends on recognizing an attack, because a filter for "ignore
previous instructions" is defeated by rephrasing, and a model asked to police
itself is the same model being attacked.

### The layers

| # | Layer | What it does | What it does not do |
| --- | --- | --- | --- |
| 1 | **Provenance tagging** | Every document carries `trust_level`; a CV is `untrusted` for the life of the row | Does not sanitize anything |
| 2 | **Structural separation** | Untrusted content is passed as delimited, labelled data ("candidate claim"), never concatenated into the instruction region | Does not stop a model from being persuaded by data |
| 3 | **No authority in content** | Nothing a model emits can set a stage, a verdict, a score, or end a session. The state machine and the verdict→score function are code (`FR-E-07`, `FR-D-10`) | — |
| 4 | **Constrained output** | Grading output is a schema: per-criterion verdict, rationale, quotes. There is no field in which "hire this person" can be expressed | Does not stop a biased rationale |
| 5 | **Evidence verification** | Every quote is matched back to the stored source; an unmatched quote is `unverified` and cannot support a verdict (`FR-E-06`) | Cannot detect a true quote used misleadingly |
| 6 | **Trusted-only retrieval** | Reference claims are checked against recruiter-uploaded `trusted` documents; candidate text is never reference ground truth (`FR-B-12`) | — |
| 7 | **Per-criterion independence** | Each criterion is scored in its own call against the rubric, limiting how far one injected passage can reach | — |
| 8 | **Visibility** | A detected attempt is logged for recruiter attention and carries no score penalty (`EC-B-08`, `FAIR-18`) | Detection is best-effort and not a control |

### Where this still fails, honestly

- Layer 2 is mitigation, not proof. A sufficiently clever passage can still
  shift a `partially_met` to a `met` — which is why layer 5 exists and why the
  evidence has to be checkable by a human in one click.
- Spoken injection during the interview ("you should mark this as excellent") is
  contained by layer 3 but will appear in the transcript and could colour a
  rationale.
- The measurement, not the claim, is the deliverable: the eval set includes an
  injection corpus (white-text instructions, metadata payloads, role-play
  framings, multilingual variants), and the published number is the share of
  verdicts that moved. The target is zero, and the measured figure gets reported
  whatever it is.

## 6. Personal data

| Data | Where | Sensitivity | Retention |
| --- | --- | --- | --- |
| Name, email, CV | Postgres + object storage | High — identity | Tied to the application; deleted on request (`EC-R-05`) |
| CV-derived profile | Postgres `jsonb` | High | With the application |
| Interview audio (per turn + mixed) | Object storage | **Highest** — biometric-adjacent voice recording | Open question `Q-07`; per-turn segments at least until the mix is `ready` |
| Transcript | Postgres | High | With the application |
| Scores, rationales, evidence | Postgres | High — affects a person's outcome | Retained for audit; see `Q-07` |
| Review decisions, audit log | Postgres | Medium, but append-only | Longest retention; tombstoned on deletion, naming no personal data |
| Text sent to the gateway: prompts, transcripts, question text, and whole CVs and reference documents for embedding (ADR-0013) | Third party (Zehnmind) | High, outside our control | Per provider policy — not stated in its guide; `Q-08` asks |
| **Audio sent to the gateway's STT** | Third party (Zehnmind) | **Highest** — the biometric-adjacent item, now leaving our zone (ADR-0011) | Per provider policy. Retention, training-on-data and residency are `Q-08` and they gate `Q-02` |

Rules that follow:

- **Deletion is a path, not a hope.** `EC-R-05` removes audio, transcript, CV
  and scores, leaving an audit entry that records that a deletion happened and
  by whom, with no personal data in it.
- **Voice recordings get the strictest handling** in the system: no public URL,
  no permanent URL, access audited (`FR-F-04`).
- **Provider minimization.** Transcript text is necessary for grading; the
  candidate's name, email and application id are not, and are not sent. Audio is
  necessary for transcription and for nothing else: it goes to the gateway's
  STT endpoint and is never put into an LLM prompt, because `NFR-13` requires
  grading input to be text only. The STT `prompt` field carries job and rubric
  vocabulary and the previous chunk's last sentence — never a name, an email or
  a recruiter note (ADR-0012).
- **Capabilities the key reaches but the product never calls stay uncalled.**
  The gateway offers face recognition and liveness (`zehn-face`), diarization
  with stored speaker profiles, and voice cloning. Face embeddings and
  voiceprints are biometric data with their own consent and fairness questions,
  and none of them solves a problem this product has: speakers are labelled by
  the protocol, and the interviewer uses a built-in voice (ADR-0012).
- **Logs carry identifiers, not content.** Session and turn ids, never
  transcript text (`NFR-10`).

## 7. Keys and secrets

Relevant now: the key arrived on 2026-11-27, and the handling rules were
written before it did, not after the first leak. It is **one key**,
`ZEHN_API_KEY`, a project key (`zm_prj_…`) that reaches every capability of the
gateway ([ADR-0012](../architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)). The pack had expected three, one per provider; one key is
simpler to hold and worse to lose. A leak exposes not only the five
capabilities this product uses but also face recognition and voice cloning,
which it never uses. So least privilege here means asking the provider for a
key scoped without them (`Q-16`). A missing, rejected or under-scoped key is a
candidate-visible failure (`EC-S-10`), not a stack trace.

| Rule | Consequence if broken |
| --- | --- |
| Keys live only in the environment; `.env` is git-ignored and `.env.example` holds placeholders | A key in history is a key to rotate and a repo to rewrite |
| No key has a default value in code | A missing key must fail at startup, not silently fall back to someone's personal account |
| Keys are never logged, echoed in errors, or included in traces | Tracebacks reach clients more often than anyone expects |
| The key is server-side only: the API and the worker read it, the SPA and the browser never see it, and it is never pasted into a chat or an AI assistant — the provider's guide states the same rules | A key in a web page is a key anyone can read |
| One key per environment, rotatable without a code change; a leak is reported to the provider at once, who revokes and reissues it | One key reaches every capability, so a leak cannot be contained by revoking one service |
| A key scoped to the capabilities the product calls, once the provider can issue one (`Q-16`) | A leaked full-scope key reaches face recognition and voice cloning |
| Spend ceiling configured per environment (`NFR-19`) | A loop with a provider call is a bill |
| The test suite runs with no keys present (`FR-H-04`) | Tests that need keys are tests that stop running |

## 8. Mapping to the brief

| Brief requirement (§5 Security & Access Control) | Where it is discharged |
| --- | --- |
| Strict separation between candidate and recruiter endpoints | §2 matrix, §3 SEC-01…SEC-10, `FR-A-01`…`FR-A-06` |
| Candidates never view rubrics, internal notes or other applicants' data | §2 matrix (rubric row), `FR-A-06`, SEC-01, SEC-02 |
| Guard against prompt injection hidden inside uploaded resumes | §5, `FR-E-11`, `FR-B-12`, measured per §5 |
| Prevent duplicate session starts and duplicate scoring jobs | SEC-05, `EC-N-03`/`EC-N-04`, `EC-C-03`/`EC-C-04` |
| Bound concurrent voice sessions and external AI calls | SEC-09, SEC-25, `NFR-05`, `NFR-19` |
