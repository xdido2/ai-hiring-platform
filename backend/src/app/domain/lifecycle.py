"""Job and application state machines as data (domain-study.md §4.1, §4.2).

Pure: services ask "is this transition legal?" and raise 409 when not
(FR-B-01). Keeping the tables here means a test can enumerate every pair.
"""

from __future__ import annotations

from app.domain.enums import ApplicationStage, JobStatus

JOB_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.draft: frozenset({JobStatus.open, JobStatus.closed}),
    JobStatus.open: frozenset({JobStatus.paused, JobStatus.closed}),
    JobStatus.paused: frozenset({JobStatus.open, JobStatus.closed}),
    # Terminal: reopening would make "which rubric applied" ambiguous; a new
    # hiring cycle is a new job row.
    JobStatus.closed: frozenset(),
}

A = ApplicationStage
# (from, to) -> who may cause it. "decision" means only services/reviews.py,
# inside the same transaction as a review_decisions row (FR-F-01).
APPLICATION_TRANSITIONS: dict[tuple[ApplicationStage, ApplicationStage], str] = {
    (A.applied, A.invited): "recruiter",
    (A.applied, A.rejected): "decision",
    (A.invited, A.screening_in_progress): "system",
    (A.invited, A.rejected): "decision",
    (A.screening_in_progress, A.pending_review): "system",
    (A.screening_in_progress, A.invited): "recruiter",  # re-invite after an abandoned session
    (A.pending_review, A.shortlisted): "decision",
    (A.pending_review, A.rejected): "decision",
    (A.pending_review, A.invited): "recruiter",  # re-screen
    # A human may reverse a terminal decision; it is still a decision row.
    (A.shortlisted, A.rejected): "decision",
    (A.rejected, A.shortlisted): "decision",
}

TERMINAL_STAGES = frozenset({A.shortlisted, A.rejected})


def can_transition_job(current: JobStatus, target: JobStatus) -> bool:
    return target in JOB_TRANSITIONS[current]


def application_transition_actor(current: ApplicationStage, target: ApplicationStage) -> str | None:
    return APPLICATION_TRANSITIONS.get((current, target))
