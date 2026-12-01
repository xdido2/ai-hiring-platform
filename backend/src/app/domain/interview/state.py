"""What an interview IS: the state the LangGraph checkpoint persists.

Plain JSON-able TypedDicts (ids are strings, numbers are ints/floats), so the
checkpoint serializer never needs to know a custom type and the state reads
the same in psql, in a test and in the graph.

Not in state, on purpose (langgraph.md): audio, the socket, latency
metrics. The socket holds nothing, which is why a refresh loses nothing.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

Role = Literal["interviewer", "candidate", "system"]
Intent = Literal["answer", "repeat", "stop", "silence"]
CriterionStatus = Literal["pending", "asked", "covered", "not_assessed", "passive"]


class Message(TypedDict):
    id: str
    role: Role
    text: str
    kind: str  # greet | cv_probe | question | followup | nudge | rephrase | repeat | wrap_up | closing | answer
    criterion_id: str | None
    turn_index: int | None  # interview_turns.turn_index once the row exists
    interrupted: bool
    flags: dict[str, bool]


class CriterionPlan(TypedDict):
    criterion_id: str
    code: str
    title: str
    kind: str
    weight: float
    probe_hint: str | None
    status: CriterionStatus
    followups: int
    reason: str | None  # why not_assessed: budget | no_answer


class Pending(TypedDict):
    """One candidate turn handed to the graph by the session service."""

    text: str
    intent: Intent
    elapsed_sec: int  # time this turn consumed, computed server-side
    turn_index: int | None


class Assessment(TypedDict):
    intent: str
    is_vague: bool
    contradicts_cv: bool
    off_target: bool
    confidence: float
    missing: str | None


def merge_messages(current: list[Message] | None, update: list[Message] | None) -> list[Message]:
    """Append, or replace in place when an id repeats.

    Replacement is how barge-in rewrites the last interviewer message to the
    text actually heard (sequences §3), without a second "corrected" copy.
    """
    result = list(current or [])
    index = {message["id"]: i for i, message in enumerate(result)}
    for message in update or []:
        if message["id"] in index:
            result[index[message["id"]]] = message
        else:
            index[message["id"]] = len(result)
            result.append(message)
    return result


class InterviewState(TypedDict, total=False):
    # snapshot of the session (FR-B-06: language, mode and budget cannot move mid-interview)
    session_id: str
    job_title: str
    persona: str | None
    language: str
    mode: str
    max_turns: int
    max_duration_sec: int
    max_followups: int
    max_cv_probes: int
    max_silence_nudges: int
    cv_profile: dict[str, Any]

    # progress
    phase: str
    messages: Annotated[list[Message], merge_messages]
    criteria: list[CriterionPlan]
    current_criterion_id: str | None
    probing_topics: list[str]
    probes_done: int
    turn_count: int
    elapsed_sec: int
    followup_depth: int
    silence_count: int
    last_assessment: Assessment | None
    wrap_reason: str | None
    end_reason: str | None

    # inputs, cleared by the node that consumes them
    init: dict[str, Any] | None
    pending: Pending | None
