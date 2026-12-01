"""S7: the interview state machine, as pure functions and as a graph on an
in-memory checkpointer. No database, no audio, no network."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.adapters.llm.fake import FakeLLM
from app.domain.interview import machine
from app.domain.interview.policy import plan_from_rubric
from app.domain.interview.state import Assessment, InterviewState, Pending
from app.graphs.interview.graph import build_interview_graph
from app.graphs.interview.state import InterviewContext

CRITERIA = [
    {"id": "c-async", "code": "async_python", "title": "Async Python", "kind": "required_skill", "weight": 0.4,
     "probe_hint": "asyncio event loop and FastAPI"},
    {"id": "c-db", "code": "db_migrations", "title": "Database migrations", "kind": "must_check_topic", "weight": 0.6,
     "probe_hint": "PostgreSQL migrations with Alembic"},
    {"id": "c-flag", "code": "blames_others", "title": "Blames others", "kind": "red_flag", "weight": 0.1,
     "probe_hint": None},
]  # fmt: skip


def base_state(**overrides: Any) -> InterviewState:
    state: InterviewState = {
        "max_turns": 6,
        "max_duration_sec": 900,
        "max_followups": 1,
        "max_cv_probes": 1,
        "max_silence_nudges": 2,
        "criteria": plan_from_rubric(CRITERIA),
        "turn_count": 0,
        "elapsed_sec": 0,
        "phase": "rubric_topics",
        "messages": [],
        "probing_topics": [],
        "probes_done": 0,
    }
    state.update(overrides)  # type: ignore[typeddict-item]
    return state


def assessment(**overrides: Any) -> Assessment:
    value: Assessment = {"intent": "answer", "is_vague": False, "contradicts_cv": False, "off_target": False,
                         "confidence": 0.9, "missing": None}  # fmt: skip
    value.update(overrides)  # type: ignore[typeddict-item]
    return value


def pending(text: str = "an answer", intent: str = "answer", **overrides: Any) -> Pending:
    value: Pending = {
        "text": text,
        "intent": intent,
        "elapsed_sec": 30,
        "turn_index": None,
    }  # type: ignore[typeddict-item]
    value.update(overrides)  # type: ignore[typeddict-item]
    return value


class TestPureRules:
    def test_next_criterion_is_highest_weight_and_never_a_red_flag(self) -> None:
        state = base_state()
        assert machine.next_criterion(state)["criterion_id"] == "c-db"  # type: ignore[index]
        state["criteria"] = [
            {**c, "status": "covered"} if c["kind"] != "red_flag" else c for c in state["criteria"]
        ]
        assert machine.next_criterion(state) is None

    def test_followup_needs_a_weak_answer_and_respects_the_cap(self) -> None:
        # FR-D-04: a deliberately vague answer produces exactly one follow-up when the cap is 1.
        state = base_state(current_criterion_id="c-db")
        assert machine.needs_followup(state, assessment(is_vague=True))
        state["criteria"] = [
            {**c, "followups": 1} if c["criterion_id"] == "c-db" else c for c in state["criteria"]
        ]
        assert not machine.needs_followup(state, assessment(is_vague=True))
        assert not machine.needs_followup(base_state(current_criterion_id="c-db"), assessment())

    def test_budget_exhaustion_routes_to_wrap_up_not_finalize(self) -> None:
        # FR-D-10 (deviation #1): never cut off mid-sentence.
        state = base_state(turn_count=6, pending=pending())
        assert machine.route_after_record(state) == "wrap_up"
        assert machine.wrap_reason_for(state) == "budget_exhausted"
        assert (
            machine.route_after_wrap_up({**state, "wrap_reason": "budget_exhausted"}) == "finalize"
        )

    def test_time_budget_counts_too(self) -> None:
        assert machine.budget_exhausted(base_state(elapsed_sec=900))

    def test_stop_and_repeat_intents(self) -> None:
        assert machine.route_after_record(base_state(pending=pending(intent="stop"))) == "wrap_up"
        assert (
            machine.wrap_reason_for(base_state(pending=pending(intent="stop"))) == "candidate_left"
        )
        assert (
            machine.route_after_record(base_state(pending=pending(intent="repeat")))
            == "repeat_question"
        )
        assert (
            machine.route_after_assess(base_state(last_assessment=assessment(intent="repeat")))
            == "repeat_question"
        )

    def test_uncovered_criteria_become_not_assessed_with_a_reason(self) -> None:
        # FR-D-03
        criteria = machine.mark_uncovered_not_assessed(base_state()["criteria"], "budget")
        scored = [c for c in criteria if c["kind"] != "red_flag"]
        assert all(c["status"] == "not_assessed" and c["reason"] == "budget" for c in scored)

    def test_opening_probes_cv_topics_first(self) -> None:
        state = base_state(phase="intro", probing_topics=["Kafka at Acme"])
        assert machine.route_next_topic(state) == "probe_cv"
        assert machine.route_next_topic({**state, "probes_done": 1}) == "next_criterion"


async def run(graph: Any, thread: str, payload: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    tokens: list[str] = []
    config = {"configurable": {"thread_id": thread}}
    async for mode, chunk in graph.astream(
        payload,
        config,
        stream_mode=["custom", "values"],
        context=InterviewContext(llm=FakeLLM(), llm_retries=0),
    ):
        if mode == "custom" and chunk["type"] == "token":
            tokens.append(chunk["text"])
    state = (await graph.aget_state(config)).values
    return tokens, state


def init_payload(**overrides: Any) -> dict[str, Any]:
    init = {
        "session_id": "s1", "job_title": "Backend Engineer", "language": "en", "mode": "text",
        "max_turns": 6, "max_duration_sec": 900, "max_followups": 1, "max_cv_probes": 1,
        "max_silence_nudges": 2, "criteria": CRITERIA, "probing_topics": ["FastAPI at Acme"],
    }  # fmt: skip
    init.update(overrides)
    return {"init": init}


def answer(text: str, intent: str = "answer") -> dict[str, Any]:
    return {"pending": pending(text, intent)}


class TestGraph:
    @pytest.fixture
    def graph(self) -> Any:
        return build_interview_graph(InMemorySaver())

    async def test_full_text_interview_covers_every_criterion(self, graph: Any) -> None:
        thread = uuid.uuid4().hex
        tokens, state = await run(graph, thread, init_payload())
        assert state["phase"] == "intro" and "introduce" in "".join(tokens)
        long_answer = "I built async services with FastAPI, asyncio tasks and PostgreSQL migrations using Alembic."
        _, state = await run(graph, thread, answer(long_answer))  # intro answer -> cv probe
        assert state["phase"] == "cv_probe"
        _, state = await run(
            graph, thread, answer(long_answer)
        )  # -> first criterion (highest weight)
        assert state["current_criterion_id"] == "c-db"
        _, state = await run(graph, thread, answer(long_answer))
        assert state["current_criterion_id"] == "c-async"
        _, state = await run(graph, thread, answer(long_answer))
        assert state["phase"] == "wrap_up" and state["wrap_reason"] == "completed"
        _, state = await run(
            graph, thread, answer("No questions, thank you very much for your time today.")
        )
        assert state["phase"] == "ended" and state["end_reason"] == "completed"
        statuses = {c["code"]: c["status"] for c in state["criteria"]}
        assert statuses == {
            "async_python": "covered",
            "db_migrations": "covered",
            "blames_others": "passive",
        }

    async def test_vague_answer_gets_exactly_one_followup(self, graph: Any) -> None:
        thread = uuid.uuid4().hex
        await run(graph, thread, init_payload(probing_topics=[]))
        long_answer = (
            "I have used asyncio and FastAPI in production for three years at two companies."
        )
        _, state = await run(graph, thread, answer(long_answer))
        assert state["current_criterion_id"] == "c-db"
        _, state = await run(graph, thread, answer("Yes, some."))
        assert state["phase"] == "follow_up" and state["messages"][-1]["kind"] == "followup"
        _, state = await run(graph, thread, answer("Still not much."))  # vague again, cap reached
        assert state["current_criterion_id"] == "c-async"
        assert state["messages"][-1]["kind"] == "question"

    async def test_budget_exhaustion_ends_politely_and_marks_not_assessed(self, graph: Any) -> None:
        thread = uuid.uuid4().hex
        await run(graph, thread, init_payload(max_turns=2, probing_topics=[]))
        long_answer = (
            "I have used asyncio and FastAPI in production for three years at two companies."
        )
        await run(graph, thread, answer(long_answer))
        _, state = await run(graph, thread, answer(long_answer))
        assert state["phase"] == "ended" and state["end_reason"] == "budget_exhausted"
        assert state["messages"][-1]["kind"] == "closing"  # spoken close, not a cut-off
        async_status = next(c for c in state["criteria"] if c["code"] == "async_python")
        assert async_status["status"] == "not_assessed" and async_status["reason"] == "budget"

    async def test_repeat_does_not_consume_budget(self, graph: Any) -> None:
        thread = uuid.uuid4().hex
        _, state = await run(graph, thread, init_payload())
        question = state["messages"][-1]["text"]
        _, state = await run(graph, thread, answer("", intent="repeat"))
        assert state["turn_count"] == 0 and state["messages"][-1]["text"] == question

    async def test_stop_ends_with_candidate_left(self, graph: Any) -> None:
        # FR-D-11
        thread = uuid.uuid4().hex
        await run(graph, thread, init_payload())
        _, state = await run(graph, thread, answer("", intent="stop"))
        assert state["end_reason"] == "candidate_left"

    async def test_silence_nudges_then_moves_on(self, graph: Any) -> None:
        # EC-B-01: nudge, rephrase, then the criterion is not_assessed and the interview continues.
        thread = uuid.uuid4().hex
        await run(graph, thread, init_payload(probing_topics=[]))
        long_answer = (
            "I have used asyncio and FastAPI in production for three years at two companies."
        )
        _, state = await run(graph, thread, answer(long_answer))
        kinds = []
        for _ in range(3):
            _, state = await run(graph, thread, answer("", intent="silence"))
            kinds.append(state["messages"][-1]["kind"])
        assert kinds == ["nudge", "rephrase", "question"]
        db = next(c for c in state["criteria"] if c["code"] == "db_migrations")
        assert db["status"] == "not_assessed" and db["reason"] == "no_answer"

    async def test_llm_failure_falls_back_to_a_fixed_question(self) -> None:
        # EC-S-04
        graph = build_interview_graph(InMemorySaver())
        failing = FakeLLM(
            overrides={"interview_question": lambda data: RuntimeError("provider down")}
        )
        config = {"configurable": {"thread_id": "fail"}}
        await graph.ainvoke(
            init_payload(), config, context=InterviewContext(llm=failing, llm_retries=1)
        )
        state = (await graph.aget_state(config)).values
        assert state["messages"][-1]["flags"] == {"fallback_question": True}
