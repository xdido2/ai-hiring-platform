# Domain study — the recruiting flow

Who the users are, where their hours go, what the system is allowed to decide,
and the exact lifecycle transitions the product has to implement. The numbers in
§1 are assumptions, labelled as such and listed for confirmation in
[open-questions.md](open-questions.md).

## 1. Where the hours actually go

The brief claims hundreds of hours lost in first-round screening. Worth turning
into arithmetic, because the shape of the number decides what the product should
automate — and what it should leave alone.

Model: one mid-level engineering role at a mid-size employer, one hiring cycle.

| Step | Volume | Unit cost | Recruiter hours |
| --- | --- | --- | --- |
| CV review | 150 applications | 4 min | 10.0 |
| Scheduling the screen (invite, reschedule, reminder, no-show follow-up) | 45 invited | 12 min | 9.0 |
| First-round screen itself | 45 screens | 30 min | 22.5 |
| Writing up notes after each screen | 45 write-ups | 10 min | 7.5 |
| Debrief with the hiring manager | 12 shortlisted | 15 min | 3.0 |
| **Total** | | | **52.0** |

Two readings follow from the table, and both shape the product:

**The screen plus its write-up is 58% of the cost** (30.0 of 52.0 hours) and it
is the step most damaged by being done at scale: by screen 30 the questions have
drifted, the notes are thinner, and nothing is comparable across candidates.
That is the step to automate.

**CV review is only 19%**, and it is the step a model is least trusted to do.
So the product does *not* replace it: it parses the CV, matches it against the
job requirements and reference material, and surfaces probing topics — the
recruiter still decides whom to invite. The gain here is better questions later,
not fewer hours now.

**Scheduling, 17%, disappears entirely** without any AI: an invite link the
candidate opens whenever they want removes the calendar negotiation, the
reschedule and the no-show slot. This is the cheapest win in the product and it
is pure engineering, not modelling.

### The candidate's cost

Not in the table above, because it is not paid in recruiter hours, but it is
half the reason the product exists: a qualified candidate waits 2-3 weeks for a
30-minute call that could have happened the evening they applied. An async
invite link collapses that wait to hours. The constraint it creates: the
interview has to work unattended, at 23:00, on whatever laptop and connection
the candidate has — which is what makes
[interview-edge-cases.md](interview-edge-cases.md) a product document rather
than an operational footnote.

## 2. Actors

Three roles exist in the system (`user_role`: `recruiter`, `hiring_manager`,
`candidate`). Two more parties shape requirements without having accounts.

| Actor | Goal | What they fear | What they must never see |
| --- | --- | --- | --- |
| **Recruiter** | Get from 150 applications to a defensible shortlist without doing 45 identical calls | Advancing a weak candidate, rejecting a strong one, being unable to explain either | — |
| **Hiring manager** | Judge whether the shortlist is worth their interview slots | Wasting slots on candidates who were screened loosely | — |
| **Candidate** | Be assessed on what they actually know, quickly, and know where they stand | Being judged by a machine on nothing they can point to; a technical failure counting against them | The rubric, scores, internal notes, other applicants, anything about the pool |
| *Compliance / whoever answers a complaint* | Reconstruct why a specific candidate was rejected, months later | An unexplainable decision with no record | — |
| *The engineering reviewer* | Interrogate the design | Prose promises with no mechanism behind them | — |

The last two have no UI but they own requirements: the audit log
(`FR-F-04`…`FR-F-06`) exists for the first, and the evidence-linking rule
(`FR-E-05`) exists because of both.

## 3. What the system decides, and what a human decides

The hard line in the product. It is the first thing to state at a defense,
because every fairness and liability question reduces to it.

**The system may:** conduct the screening conversation; transcribe it; score
each rubric criterion with a verdict and a confidence; attach exact quoted
evidence with timestamps; check technical claims against the uploaded reference
material; produce a *recommendation* (`advance` / `reject` / `borderline`); rank
and compare candidates on request.

**Only a human may:** change a candidate's stage to `shortlisted` or
`rejected`; override any score; communicate an outcome to a candidate; close or
reopen a job.

**The system must never:** reject a candidate without a recorded human decision;
act on a recommendation automatically; score anything the rubric does not name;
score how someone sounds (accent, fluency, voice) rather than what they said;
reveal the rubric or any score to a candidate; continue an interview after the
candidate asks to stop.

The AI's output is therefore **evidence plus a recommendation**, never a
decision. `review_decisions` with an explicit actor is the only path to a
terminal stage, and `audit_log` records who decided and why
([../architecture/diagrams/erd.md](../architecture/diagrams/erd.md) view 4).

## 4. Lifecycles and legal transitions

Three state machines, each with a different owner. Mixing them up is the usual
source of bugs here: the application stage is a *recruiting* fact, the session
status is a *technical* fact, and they must not be derived from each other.

### 4.1 Job — `job_status`

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> open: recruiter publishes
    open --> paused: recruiter pauses intake
    paused --> open: recruiter resumes
    open --> closed: recruiter closes
    paused --> closed: recruiter closes
    draft --> closed: recruiter abandons
    closed --> [*]
```

| Rule | Reason |
| --- | --- |
| A job may only be published with an `active` rubric whose criterion weights sum to 1 | A job open for applications with no scoring definition produces interviews that cannot be graded |
| `paused` blocks new applications; interviews already invited still run | Pausing intake must not strand a candidate who already holds an invite |
| `closed` is terminal: no new applications, no new invites; existing applications stay reviewable | Reopening would make "which rubric applied to this candidate" ambiguous. A new cycle is a new job |
| A rubric that has been interviewed against is immutable; editing creates a new version | Two candidates graded against "the rubric" must mean the same rubric |

### 4.2 Application — `application_stage`

```mermaid
stateDiagram-v2
    [*] --> applied
    applied --> invited: recruiter invites
    applied --> rejected: recruiter rejects on CV
    invited --> screening_in_progress: candidate starts session
    invited --> rejected: recruiter rejects
    screening_in_progress --> pending_review: session completed, grading queued
    screening_in_progress --> invited: session abandoned, recruiter re-invites
    pending_review --> shortlisted: recruiter decision
    pending_review --> rejected: recruiter decision
    pending_review --> invited: recruiter orders a re-screen
    shortlisted --> [*]
    rejected --> [*]
```

| Transition | Trigger | Actor |
| --- | --- | --- |
| → `applied` | CV uploaded, or bulk import | candidate / recruiter |
| → `invited` | invite issued | recruiter |
| → `screening_in_progress` | first successful session start | system |
| → `pending_review` | session reaches a terminal status and a grading run is queued | system |
| → `shortlisted` / `rejected` | explicit recorded decision | recruiter or hiring manager |
| → `invited` (re-screen) | abandoned session or recruiter override | recruiter |

Two rules that are easy to get wrong:

- **Grading completing does not advance the stage.** It moves the *grading run*
  to `awaiting_review`. The application sits in `pending_review` until a human
  acts. This is the human decision gate, expressed as a state rather than as a
  convention.
- **An abandoned session does not reject anyone.** Technical failure is not
  evidence about a candidate. The stage returns to the recruiter's hands.

### 4.3 Interview session — `session_status`

```mermaid
stateDiagram-v2
    [*] --> pending: invite opened, session created
    pending --> active: media ready, first turn
    pending --> expired: invite window passes unused
    active --> disconnected: socket drops
    disconnected --> active: candidate rejoins inside the grace window
    disconnected --> abandoned: grace window expires
    active --> completed: wrap-up, budget exhausted, or recruiter abort
    abandoned --> [*]
    completed --> [*]
    expired --> [*]
```

`session_end_reason` records *why* a session ended (`completed`,
`budget_exhausted`, `candidate_left`, `timeout`, `error`,
`aborted_by_recruiter`) because the status alone cannot distinguish a clean
finish from a budget cut-off, and grading needs to know which it was.

At most one non-terminal session may exist per application
(`ux_sessions_one_live_per_application`) — the constraint that makes the
double-join edge cases (`EC-N-03`, `EC-N-04`) impossible rather than merely
unlikely.

## 5. Volume and shape assumptions

These drive capacity, storage and latency requirements. All are assumptions
(`A-01`…`A-06` in [open-questions.md](open-questions.md)).

| Quantity | Assumed value | Consequence |
| --- | --- | --- |
| Applications per job | 150 | Comparison UI must paginate and rank, not list |
| Invited per job | 45 | Scorecard review is the recruiter's main screen |
| Interview duration | 15-20 min, configurable per job | Session audio ≈ 38 MB raw PCM (16 kHz mono 16-bit) or ≈ 5 MB Opus |
| Turns per interview | 12-20 candidate turns | Checkpoint per turn is cheap; a 20-turn history fits one LLM context |
| Documents per job | 3-6 (job spec, handbook, technical guide, rubric source) | Corpus per job is small; retrieval quality matters more than scale |
| Documents per candidate | 1 CV | Parse cost is per application, not per turn |
| Concurrent live interviews | **1-2 on the dev host** | A hard cap in config with a documented rejection path, not a hope ([../architecture/constraints.md](../architecture/constraints.md)) |
| Audio retention | open question (`Q-07`) | Drives whether per-turn objects survive after the mixed recording is ready |

The important asymmetry: the corpus is **small** and the latency budget is
**tight**. That ranks a cheap, well-measured retrieval setup above a scalable
one, and it is why pgvector inside the existing Postgres is the default rather
than a dedicated vector service.

## 6. What a good first-round screen actually covers

The interview content is a product decision, not a prompt detail. It bounds what
the state machine has to support
([../architecture/diagrams/langgraph.md](../architecture/diagrams/langgraph.md)).

A 20-minute screen can establish four things, and the `interview_phase` enum
maps onto them one-to-one:

| Phase | Purpose | Failure mode if skipped |
| --- | --- | --- |
| `intro` | Consent, format, duration, that it is recorded, how to ask for a repeat | A candidate who does not know the rules is being tested on the rules |
| `cv_probe` | Confirm that claims on the CV are real and owned by the candidate | The highest-signal, cheapest check in screening, and the one a generic question set misses |
| `rubric_topics` | Cover every `must_check_topic` and `required_skill` once | A criterion with no question becomes `not_assessed` — honest, but a wasted interview |
| `follow_up` | Probe vague, contradictory or suspiciously fluent answers | Without it, the product rewards confident wording over knowledge |
| `wrap_up` | Candidate questions, what happens next, thanks | The candidate's only read on fairness is how it ended |

What the screen is explicitly **not**: a technical deep-dive, a coding
assessment, a take-home, a culture interview, or a salary conversation. Each of
those is a later round with a human in it, and attempting any of them inside a
20-minute automated call is how an automated screen earns its bad reputation.

Consequence for scoring: a first-round screen can justify *"has credibly
done this"* or *"could not describe it"*, and it cannot justify *"is a strong
engineer"*. Criterion verdicts are therefore deliberately coarse —
`met` / `partially_met` / `not_met` / `not_assessed` — because a 20-minute
conversation does not carry the precision a 1-10 scale implies.

`criterion_scores` does hold a numeric `score`, and the rule that keeps it
honest is that **the model never emits a number**: it picks a verdict, and the
score is a fixed function of that verdict (`met` → 1.0, `partially_met` → 0.5,
`not_met` → 0, `not_assessed` → excluded and the remaining weights
renormalized). The number exists so criteria can be weighted into a comparable
total, not so the model can express a confidence it does not have. See
`FR-E-07` in [requirements.md](requirements.md) and `FAIR-01` in
[fairness-risks.md](fairness-risks.md).

## 7. Glossary

Terms used with a precise meaning across both packs.

| Term | Meaning here |
| --- | --- |
| **Job opening** | A role with a lifecycle, one active rubric version, and a set of reference documents |
| **Rubric** | A versioned, immutable-once-used set of criteria with weights summing to 1 |
| **Criterion** | One scorable item, of kind `required_skill`, `must_check_topic` or `red_flag` |
| **Reference document** | Recruiter-uploaded, `trusted` content: job spec, handbook, technical guide |
| **Resume / CV** | Candidate-uploaded, `untrusted` content. Quoted and probed, never obeyed |
| **Application** | One candidate against one job, carrying the recruiting stage |
| **Invite** | A single-purpose, expiring, revocable token that opens exactly one application's session |
| **Session** | One live interview attempt: status, phase, budgets, recording, LangGraph `thread_id` |
| **Turn** | One utterance by `interviewer`, `candidate` or `system`, with audio offsets in ms from session start |
| **Grading run** | One idempotent evaluation of one completed session against one rubric version |
| **Evidence** | An exact quote with its source (`transcript` / `resume` / `reference_doc`) and a verification status |
| **Quote verification** | Matching a cited quote back to the stored transcript: `verified_exact`, `verified_fuzzy`, or `unverified` |
| **Review decision** | A recorded human act (`approve_ai`, `override_advance`, `override_reject`, `shortlist`, `reject`) with an actor and a reason |
| **Turn latency (TTFA)** | Candidate's last speech sample → first interviewer audio sample at the speaker |
| **Budget** | The configured ceiling on interview duration and turns, per job |
