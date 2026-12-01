"""Legal transitions, budgets and the follow-up rule. Pure functions.

Every conditional edge of the interview graph (graphs/interview/graph.py)
calls one of the `route_*` functions here, so the whole topology's decision
logic is unit-testable with dicts: no LLM, no database, no audio
(workflow.md S7).

Where the design docs disagreed, resolved as:
- budget exhaustion goes through `wrap_up`, never straight to `finalize`, so
  the interview never cuts off mid-sentence (FR-D-10);
- the follow-up cap is per criterion and configurable, default 1 (FR-D-04).
"""

from __future__ import annotations

from app.domain.interview.state import Assessment, CriterionPlan, InterviewState, Message

SCORED_KINDS = ("required_skill", "must_check_topic")
MIN_SECONDS_FOR_A_TOPIC = 30


def budget_exhausted(state: InterviewState) -> bool:
    return (
        state.get("turn_count", 0) >= state["max_turns"]
        or state.get("elapsed_sec", 0) >= state["max_duration_sec"]
    )


def budget_allows_topic(state: InterviewState) -> bool:
    turns_left = state["max_turns"] - state.get("turn_count", 0)
    seconds_left = state["max_duration_sec"] - state.get("elapsed_sec", 0)
    return turns_left >= 1 and seconds_left >= MIN_SECONDS_FOR_A_TOPIC


def last_interviewer_message(state: InterviewState) -> Message | None:
    for message in reversed(state.get("messages") or []):
        if message["role"] == "interviewer":
            return message
    return None


def current_criterion(state: InterviewState) -> CriterionPlan | None:
    wanted = state.get("current_criterion_id")
    return next((c for c in state.get("criteria") or [] if c["criterion_id"] == wanted), None)


def next_criterion(state: InterviewState) -> CriterionPlan | None:
    """Highest-weight criterion not yet asked; rubric order breaks ties.
    Red flags are never asked directly: they are scored only if they surface."""
    pending = [
        (index, c)
        for index, c in enumerate(state.get("criteria") or [])
        if c["status"] == "pending" and c["kind"] in SCORED_KINDS
    ]
    if not pending:
        return None
    return min(pending, key=lambda item: (-item[1]["weight"], item[0]))[1]


def needs_followup(state: InterviewState, assessment: Assessment) -> bool:
    criterion = current_criterion(state)
    if criterion is None:  # the intro answer is never followed up
        return False
    weak = assessment["is_vague"] or assessment["contradicts_cv"] or assessment["off_target"]
    return weak and criterion["followups"] < state["max_followups"]


# ---------------------------------------------------------------- routes


def route_after_load(state: InterviewState) -> str:
    if not state.get("messages"):
        return "greet"
    if state.get("pending") is None:
        return "end"  # resumed without new input: nothing to do
    return "record_answer"


def route_after_record(state: InterviewState) -> str:
    pending = state.get("pending")
    assert pending is not None
    if state.get("phase") == "wrap_up":
        return "finalize"  # the reply to "any questions?"
    if pending["intent"] == "stop":
        return "wrap_up"
    if pending["intent"] == "repeat":
        return "repeat_question"
    if pending["intent"] == "silence":
        return "handle_silence"
    if budget_exhausted(state):
        return "wrap_up"
    return "assess_answer"


def route_after_assess(state: InterviewState) -> str:
    assessment = state.get("last_assessment")
    if assessment is None:
        return "mark_covered"  # degraded: assessment kept failing (langgraph.md retry rule)
    if assessment["intent"] == "repeat":
        return "repeat_question"
    if assessment["intent"] == "stop":
        return "wrap_up"
    if needs_followup(state, assessment):
        return "ask_followup"
    return "mark_covered"


def route_next_topic(state: InterviewState) -> str:
    """After an answer is accepted (or a criterion is given up on)."""
    topics = state.get("probing_topics") or []
    probes_done = state.get("probes_done", 0)
    in_opening = state.get("phase") in ("intro", "cv_probe")
    if not budget_allows_topic(state):
        return "wrap_up"
    if in_opening and probes_done < min(len(topics), state["max_cv_probes"]):
        return "probe_cv"
    if next_criterion(state) is not None:
        return "next_criterion"
    return "wrap_up"


def route_after_silence(state: InterviewState) -> str:
    # The node has already counted this silence; past the nudge budget the
    # criterion is given up as not_assessed and the interview moves on (EC-B-01).
    if state.get("silence_count", 0) <= state["max_silence_nudges"]:
        return "end"
    return route_next_topic(state)


def route_after_wrap_up(state: InterviewState) -> str:
    # Normal wrap-up waits for one reply; every other reason closes now.
    return "end" if state.get("wrap_reason") == "completed" else "finalize"


def wrap_reason_for(state: InterviewState) -> str:
    pending = state.get("pending")
    if pending and pending["intent"] == "stop":
        return "candidate_left"
    if state.get("last_assessment") and state["last_assessment"]["intent"] == "stop":  # type: ignore[index]
        return "candidate_left"
    if budget_exhausted(state) or not budget_allows_topic(state):
        return "budget_exhausted"
    return "completed"


END_REASON = {
    "completed": "completed",
    "budget_exhausted": "budget_exhausted",
    "candidate_left": "candidate_left",
}


def mark_uncovered_not_assessed(criteria: list[CriterionPlan], reason: str) -> list[CriterionPlan]:
    """FR-D-03: every criterion is covered or explicitly not_assessed, with the reason."""
    return [
        {**c, "status": "not_assessed", "reason": reason}
        if c["status"] in ("pending", "asked") and c["kind"] in SCORED_KINDS
        else c
        for c in criteria
    ]
