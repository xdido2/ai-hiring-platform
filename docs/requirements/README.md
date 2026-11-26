# Phase 1 — Requirements & problem discovery

What the product has to do, what can go wrong, and what it is not allowed to
do. Written before implementation, and ahead of the approval gate that unblocks
coding.

The brief ([../brief.md](../brief.md) §3.1) names four things to study before
designing anything: the recruiting flow, live interview edge cases, grading
fairness risks, and the candidate/recruiter security boundary. There is one
document per theme, plus a numbered requirement list that the design pack and
the test suite both point back to.

## The documents

| Document | Answers | Status |
| --- | --- | --- |
| [domain-study.md](domain-study.md) | Who uses this, where the hours actually go, which lifecycle transitions exist and who may trigger them | written, pending review |
| [requirements.md](requirements.md) | Numbered functional and non-functional requirements, each with an observable acceptance criterion and how it gets verified | written, pending review |
| [interview-edge-cases.md](interview-edge-cases.md) | Everything that can go wrong during a live interview, and the required behaviour for each | written, pending review |
| [fairness-risks.md](fairness-risks.md) | How this product could score someone unfairly, what stops it, and what it cannot fix | written, pending review |
| [security-boundaries.md](security-boundaries.md) | Trust zones, the RBAC matrix, the attack catalogue, prompt-injection containment, PII and key handling | written, pending review |
| [open-questions.md](open-questions.md) | What needs a decision from outside the project, what is blocked on API keys, what is blocked on measurement | written, pending review |

## Honest note on the order of work

The architecture pack in [../architecture/](../architecture/) was drafted before
this one. That is the wrong order on paper, and it is stated here rather than
hidden: the design exists, so these documents are partly a re-derivation of the
problem from a design that already assumed answers.

The rule applied while writing: **where this pack contradicts the design pack,
the design changes.** Every such collision is recorded in
[open-questions.md](open-questions.md) with the resolution, so the gap between
the two is visible instead of smoothed over.

## Requirement ID scheme

Used across both packs, so a diagram, an ADR and a test can all cite the same
requirement.

| Prefix | Meaning | Lives in |
| --- | --- | --- |
| `FR-x-nn` | Functional requirement, grouped by area (`A` identity … `H` ops) | [requirements.md](requirements.md) |
| `NFR-nn` | Non-functional requirement with a number attached to it | [requirements.md](requirements.md) |
| `EC-x-nn` | Edge case with required behaviour | [interview-edge-cases.md](interview-edge-cases.md) |
| `FAIR-nn` | Fairness risk and its mitigation | [fairness-risks.md](fairness-risks.md) |
| `SEC-nn` | Attacker goal and the control that blocks it | [security-boundaries.md](security-boundaries.md) |
| `A-nn` | Assumption not yet confirmed by a stakeholder | [open-questions.md](open-questions.md) |
| `Q-nn` | Open question for the reviewer | [open-questions.md](open-questions.md) |

A requirement with no acceptance criterion is not a requirement, it is a wish.
Every row in [requirements.md](requirements.md) has to be checkable by a test, a
measurement, or a demonstrated screen.

## The approval gate

Implementation is blocked until this pack and the design pack are approved, and
until provider API keys are issued. The sequencing that follows from that:

1. **Now → review.** Phase 1 pack, the remaining ADRs, and consistency between
   the requirements and the diagrams.
2. **Review.** Requirements, diagrams and trade-off rationale presented
   together. The questions expected are collected in
   [open-questions.md](open-questions.md).
3. **After approval + keys.** Phase 3 begins at slice S1 of
   [../architecture/workflow.md](../architecture/workflow.md). Nothing in the
   backlog starts earlier.

What can be measured without keys is being measured anyway — the local half of
the voice latency spike (VAD, STT, TTS) needs no provider account, and two ADRs
are gated on its numbers. See
[../architecture/spike-voice-latency.md](../architecture/spike-voice-latency.md).

## Reading path for a reviewer, 20 minutes

1. [domain-study.md](domain-study.md) §1 and §3 — the problem, and the line
   between what the system decides and what a human decides.
2. [requirements.md](requirements.md) — the `Must` rows and the traceability
   table at the end.
3. [fairness-risks.md](fairness-risks.md) §7 — what gets measured and published.
4. [security-boundaries.md](security-boundaries.md) §2 and §5 — the RBAC matrix
   and prompt-injection containment.
5. [../architecture/diagrams/erd.md](../architecture/diagrams/erd.md)
   §"Constraints that carry product requirements" — where the prose above turns
   into database constraints.
