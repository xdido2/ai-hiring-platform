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
| [open-questions.md](open-questions.md) | What needs a decision from outside the project, what is blocked on the provider's answers, what is blocked on measurement | written, pending review |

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

Implementation is blocked until this pack and the design pack are approved. The
provider key, the other blocker, arrived on 2026-11-27. The sequencing that
follows from that:

1. **Now → review.** Phase 1 pack, the remaining ADRs, and consistency between
   the requirements and the diagrams.
2. **Review.** Requirements, diagrams and trade-off rationale presented
   together. The questions expected are collected in
   [open-questions.md](open-questions.md).
3. **After approval.** Phase 3 begins at slice S1 of
   [../architecture/workflow.md](../architecture/workflow.md). Nothing in the
   backlog starts earlier.

**Keys were confirmed on 2026-11-27** for LLM, STT and TTS, which is a
decision, not a measurement, and it moved the design: speech no longer runs on
this host
([ADR-0011](../architecture/decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
The provider was named and measured the same day: one gateway, **Zehnmind**,
for every AI call, with no streaming STT or TTS. The voice path became
pause-chunked STT and sentence-level TTS ([ADR-0012](../architecture/decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)), the embedder and the reranker
went hosted too ([ADR-0013](../architecture/decisions/0013-hosted-embeddings-and-reranking.md)), and Uzbek became the primary demo language (`Q-05`).
What the provider's guide leaves unstated — rate limit, pricing, context window,
a scoped key — is `Q-16`; its data terms are still `Q-08`.

What can be measured now, before approval: the voice latency spike
([../architecture/spike-voice-latency.md](../architecture/spike-voice-latency.md)),
which the key unblocked, and the retrieval numbers — Recall@k across chunking
variants, with and without reranking — which need only the eval corpus.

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
