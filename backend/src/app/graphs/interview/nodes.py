"""Interview graph nodes (langgraph.md "Interview graph").

Each node returns a partial state update; LangGraph checkpoints after every
node. Decisions ("follow up or move on?") are domain/interview/machine.py
functions; nodes only call the model and assemble messages.

Streaming: a node that speaks pushes its tokens out through the LangGraph
stream writer as they arrive (`{"type": "token", ...}`), so the session
service can cut sentences for TTS while the model is still writing
(ADR-0012). The finished message lands in state only when the node returns,
so a barge-in that cancels the run mid-node leaves the checkpoint *before*
the question; the service then commits the text actually heard with
`aupdate_state(..., as_node=...)`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from typing import Any

from langgraph.runtime import Runtime

from app.adapters.gateway.limiter import Priority
from app.domain.interview import machine
from app.domain.interview.policy import fallback_text, history_for_prompt, plan_from_rubric
from app.domain.interview.state import Assessment, InterviewState, Message
from app.graphs.interview.state import InterviewContext
from app.services import prompts

log = logging.getLogger("app.interview")

Update = dict[str, Any]


def _message(
    kind: str, text: str, *, criterion_id: str | None = None, flags: dict[str, bool] | None = None
) -> Message:
    return Message(
        id=uuid.uuid4().hex,
        role="interviewer",
        text=text.strip(),
        kind=kind,
        criterion_id=criterion_id,
        turn_index=None,
        interrupted=False,
        flags=flags or {},
    )


async def _speak(
    state: InterviewState,
    runtime: Runtime[InterviewContext],
    kind: str,
    *,
    criterion: dict[str, Any] | None = None,
    topic: str | None = None,
    reason: str | None = None,
    missing: str | None = None,
) -> Message:
    """Stream one interviewer utterance; fall back to a fixed question on failure."""
    writer = runtime.stream_writer
    context = runtime.context
    message_id = uuid.uuid4().hex
    writer({"type": "utterance_start", "id": message_id, "kind": kind})
    messages = prompts.interview_question(
        kind=kind,
        language=state["language"],
        persona=state.get("persona"),
        job_title=state["job_title"],
        history=history_for_prompt(state.get("messages") or []),
        criterion=criterion,
        topic=topic,
        reason=reason,
        missing=missing,
    )
    text = ""
    flags: dict[str, bool] = {}
    for attempt in range(context.llm_retries + 1):
        parts: list[str] = []
        started = time.perf_counter()
        first = True
        try:
            stream = context.llm.stream(messages, priority=Priority.LIVE, max_tokens=300)
            async with contextlib.aclosing(stream):  # type: ignore[type-var]
                async for delta in stream:
                    if context.stop_event is not None and context.stop_event.is_set():
                        flags["interrupted"] = True
                        break
                    if delta.text:
                        if first:
                            writer(
                                {
                                    "type": "ttft",
                                    "id": message_id,
                                    "ms": int((time.perf_counter() - started) * 1000),
                                }
                            )
                            first = False
                        parts.append(delta.text)
                        writer({"type": "token", "id": message_id, "text": delta.text})
                    if delta.final is not None:
                        writer(
                            {
                                "type": "usage",
                                "prompt": delta.final.prompt_tokens,
                                "completion": delta.final.completion_tokens,
                            }
                        )
            text = "".join(parts).strip()
            if text or flags.get("interrupted"):
                break
        except asyncio.CancelledError:
            raise
        except Exception as error:  # EC-S-04: bounded retry, then a fixed question
            log.warning(
                "interviewer llm failed", extra={"attempt": attempt, "error": type(error).__name__}
            )
            if parts:  # already spoken in part: never replay a half-heard sentence
                text = "".join(parts).strip()
                flags["llm_truncated"] = True
                break
            await asyncio.sleep(0.4 * (attempt + 1))
    if not text and not flags.get("interrupted"):
        text = fallback_text(kind, state["language"], topic=topic or (criterion or {}).get("title"))
        flags["fallback_question"] = True
        writer({"type": "token", "id": message_id, "text": text})
    writer({"type": "utterance_end", "id": message_id})
    message = _message(kind, text, criterion_id=(criterion or {}).get("criterion_id"), flags=flags)
    message["id"] = message_id
    return message


# ------------------------------------------------------------------ nodes


async def load_or_init(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    init = state.get("init")
    if init is None or state.get("phase"):
        return {"init": None} if init is not None else {}
    return {
        "init": None,
        "session_id": init["session_id"],
        "job_title": init["job_title"],
        "persona": init.get("persona"),
        "language": init["language"],
        "mode": init["mode"],
        "max_turns": init["max_turns"],
        "max_duration_sec": init["max_duration_sec"],
        "max_followups": init["max_followups"],
        "max_cv_probes": init["max_cv_probes"],
        "max_silence_nudges": init["max_silence_nudges"],
        "cv_profile": init.get("cv_profile") or {},
        "probing_topics": list(init.get("probing_topics") or []),
        "criteria": plan_from_rubric(init["criteria"]),
        "phase": "intro",
        "messages": [],
        "turn_count": 0,
        "elapsed_sec": 0,
        "followup_depth": 0,
        "silence_count": 0,
        "probes_done": 0,
        "current_criterion_id": None,
        "last_assessment": None,
        "wrap_reason": None,
        "end_reason": None,
    }


async def greet(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    message = await _speak(state, runtime, "greet")
    return {"messages": [message], "phase": "intro", "pending": None}


async def record_answer(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    pending = state["pending"]
    assert pending is not None
    update: Update = {"elapsed_sec": state.get("elapsed_sec", 0) + max(0, pending["elapsed_sec"])}
    if pending["intent"] != "silence" and pending["text"].strip():
        update["messages"] = [
            Message(
                id=uuid.uuid4().hex,
                role="candidate",
                text=pending["text"],
                kind="answer",
                criterion_id=state.get("current_criterion_id"),
                turn_index=pending["turn_index"],
                interrupted=False,
                flags={},
            )
        ]
        update["silence_count"] = 0
    # Repeat and stop requests do not consume the turn budget (EC-B-05).
    if pending["intent"] == "answer" and state.get("phase") != "wrap_up":
        update["turn_count"] = state.get("turn_count", 0) + 1
    return update


async def assess_answer(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    pending = state["pending"]
    assert pending is not None
    last = machine.last_interviewer_message(state)
    criterion = machine.current_criterion(state)
    messages = prompts.assess_answer(
        question=last["text"] if last else "",
        answer=pending["text"],
        criterion=dict(criterion) if criterion else None,
        cv_profile=state.get("cv_profile"),
    )
    assessment: Assessment | None = None
    # EC-S-05: schema-invalid output is re-asked once; it never reaches the candidate.
    for _ in range(2):
        try:
            result = await runtime.context.llm.complete(
                messages,
                priority=Priority.LIVE,
                json_schema=prompts.ASSESS_SCHEMA,
                max_tokens=300,
                temperature=0,
            )
            runtime.stream_writer(
                {
                    "type": "usage",
                    "prompt": result.prompt_tokens,
                    "completion": result.completion_tokens,
                }
            )
            raw = json.loads(result.text[result.text.find("{") : result.text.rfind("}") + 1])
            assessment = Assessment(
                intent=str(raw.get("intent", "answer")),
                is_vague=bool(raw.get("is_vague", False)),
                contradicts_cv=bool(raw.get("contradicts_cv", False)),
                off_target=bool(raw.get("off_target", False)),
                confidence=float(raw.get("confidence", 0.5)),
                missing=raw.get("missing"),
            )
            break
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("assessment failed", extra={"error": type(error).__name__})
    update: Update = {"last_assessment": assessment}
    if assessment and assessment["intent"] == "repeat":
        update["turn_count"] = max(0, state.get("turn_count", 0) - 1)  # refund (EC-B-05)
    return update


async def mark_covered(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    current = state.get("current_criterion_id")
    criteria = [
        {**c, "status": "covered"} if c["criterion_id"] == current and c["status"] == "asked" else c
        for c in state.get("criteria") or []
    ]
    return {"criteria": criteria, "followup_depth": 0, "current_criterion_id": None}


async def ask_followup(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    criterion = machine.current_criterion(state)
    assert criterion is not None
    assessment = state.get("last_assessment")
    message = await _speak(
        state,
        runtime,
        "followup",
        criterion=dict(criterion),
        missing=assessment["missing"] if assessment else None,
    )
    criteria = [
        {**c, "followups": c["followups"] + 1}
        if c["criterion_id"] == criterion["criterion_id"]
        else c
        for c in state.get("criteria") or []
    ]
    return {
        "messages": [message],
        "criteria": criteria,
        "followup_depth": state.get("followup_depth", 0) + 1,
        "phase": "follow_up",
        "silence_count": 0,
        "pending": None,
    }


async def probe_cv(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    index = state.get("probes_done", 0)
    topic = (state.get("probing_topics") or [])[index]
    message = await _speak(state, runtime, "cv_probe", topic=topic)
    return {
        "messages": [message],
        "probes_done": index + 1,
        "phase": "cv_probe",
        "silence_count": 0,
        "pending": None,
    }


async def next_criterion(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    chosen = machine.next_criterion(state)
    assert chosen is not None
    message = await _speak(state, runtime, "question", criterion=dict(chosen))
    criteria = [
        {**c, "status": "asked"} if c["criterion_id"] == chosen["criterion_id"] else c
        for c in state.get("criteria") or []
    ]
    return {
        "messages": [message],
        "criteria": criteria,
        "current_criterion_id": chosen["criterion_id"],
        "phase": "rubric_topics",
        "followup_depth": 0,
        "silence_count": 0,
        "pending": None,
    }


async def repeat_question(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    last = machine.last_interviewer_message(state)
    text = last["text"] if last else fallback_text("nudge", state["language"])
    message = _message("repeat", text, criterion_id=last["criterion_id"] if last else None)
    writer = runtime.stream_writer
    writer({"type": "utterance_start", "id": message["id"], "kind": "repeat"})
    writer({"type": "token", "id": message["id"], "text": text})
    writer({"type": "utterance_end", "id": message["id"]})
    return {"messages": [message], "pending": None}


async def handle_silence(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    count = state.get("silence_count", 0) + 1
    if count <= state["max_silence_nudges"]:
        criterion = machine.current_criterion(state)
        kind = "nudge" if count == 1 else "rephrase"
        message = await _speak(
            state, runtime, kind, criterion=dict(criterion) if criterion else None
        )
        return {"messages": [message], "silence_count": count, "pending": None}
    current = state.get("current_criterion_id")
    criteria = [
        {**c, "status": "not_assessed", "reason": "no_answer"}
        if c["criterion_id"] == current
        else c
        for c in state.get("criteria") or []
    ]
    return {"criteria": criteria, "silence_count": count, "current_criterion_id": None}


async def wrap_up(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    reason = machine.wrap_reason_for(state)
    criteria = state.get("criteria") or []
    if reason != "completed":
        criteria = machine.mark_uncovered_not_assessed(
            criteria, "budget" if reason != "candidate_left" else reason
        )
    kind = "wrap_up" if reason == "completed" else "closing"
    message = await _speak(state, runtime, kind, reason=reason)
    return {
        "messages": [message],
        "criteria": criteria,
        "phase": "wrap_up",
        "wrap_reason": reason,
        "pending": None,
    }


async def finalize(state: InterviewState, runtime: Runtime[InterviewContext]) -> Update:
    reason = state.get("wrap_reason") or "completed"
    update: Update = {
        "phase": "ended",
        "end_reason": machine.END_REASON.get(reason, "completed"),
        "criteria": machine.mark_uncovered_not_assessed(state.get("criteria") or [], "budget"),
        "pending": None,
    }
    if reason == "completed":
        update["messages"] = [await _speak(state, runtime, "closing", reason=reason)]
    return update
