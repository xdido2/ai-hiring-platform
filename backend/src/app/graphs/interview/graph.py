"""Interview graph topology (langgraph.md). Topology only: nodes in nodes.py,
predicates in domain/interview/machine.py.

    START -> load_or_init -+-> greet ---------------------------------> END
                           +-> record_answer -+-> assess_answer -+-> ask_followup -> END
                           |                  |                  +-> mark_covered -+-> probe_cv -------> END
                           |                  |                  |                 +-> next_criterion --> END
                           |                  |                  |                 +-> wrap_up
                           |                  |                  +-> repeat_question -> END
                           |                  +-> repeat_question / handle_silence / wrap_up / finalize
                           +-> END (resumed without input)
    wrap_up -+-> END (normal: waits for one reply)
             +-> finalize -> END (budget, stop)

No `interrupt()` here (langgraph.md: "no human interrupt in this graph"):
"await candidate" means the run ends, and the next candidate turn is a fresh
invocation on the same thread_id that re-enters at load_or_init.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.domain.interview import machine
from app.graphs.interview import nodes
from app.graphs.interview.state import InterviewContext, InterviewState


def build_interview_graph(checkpointer: Any) -> Any:
    graph = StateGraph(InterviewState, context_schema=InterviewContext)
    for name in (
        "load_or_init",
        "greet",
        "record_answer",
        "assess_answer",
        "mark_covered",
        "ask_followup",
        "probe_cv",
        "next_criterion",
        "repeat_question",
        "handle_silence",
        "wrap_up",
        "finalize",
    ):
        graph.add_node(name, getattr(nodes, name))

    graph.add_edge(START, "load_or_init")
    graph.add_conditional_edges(
        "load_or_init",
        machine.route_after_load,
        {"greet": "greet", "record_answer": "record_answer", "end": END},
    )
    graph.add_conditional_edges(
        "record_answer",
        machine.route_after_record,
        {
            "assess_answer": "assess_answer",
            "repeat_question": "repeat_question",
            "handle_silence": "handle_silence",
            "wrap_up": "wrap_up",
            "finalize": "finalize",
        },
    )
    graph.add_conditional_edges(
        "assess_answer",
        machine.route_after_assess,
        {
            "ask_followup": "ask_followup",
            "mark_covered": "mark_covered",
            "repeat_question": "repeat_question",
            "wrap_up": "wrap_up",
        },
    )
    topic_routes: dict[Hashable, str] = {
        "probe_cv": "probe_cv",
        "next_criterion": "next_criterion",
        "wrap_up": "wrap_up",
    }
    graph.add_conditional_edges("mark_covered", machine.route_next_topic, topic_routes)
    graph.add_conditional_edges(
        "handle_silence", machine.route_after_silence, {**topic_routes, "end": str(END)}
    )
    graph.add_conditional_edges(
        "wrap_up", machine.route_after_wrap_up, {"end": END, "finalize": "finalize"}
    )
    for terminal in (
        "greet",
        "ask_followup",
        "probe_cv",
        "next_criterion",
        "repeat_question",
        "finalize",
    ):
        graph.add_edge(terminal, END)

    return graph.compile(checkpointer=checkpointer, name="interview")
