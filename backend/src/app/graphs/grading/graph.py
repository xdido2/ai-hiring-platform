"""Grading graph topology (langgraph.md).

    START -> load_transcript -> plan -+-> select_evidence -> ground -> score_criterion
                                      |        ^                          |
                                      |        |                    verify_quotes
                                      |        +---- persist_criterion <--+
                                      |                    | (queue empty)
                                      +--------------------+-> aggregate -+-> human_review -> apply_decision -> complete -> END
                                                                          +-> complete -> END

The criterion loop is sequential, not a fan-out: a resume picks up at the
next unscored criterion, and each criterion is an independent call (FAIR-06).
`human_review` is the only interrupt; it is reached when any criterion needs
review or the total is borderline (FR-E-08).
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from app.graphs.grading import nodes
from app.graphs.grading.state import GradingContext, GradingState


def _has_queue(state: GradingState) -> str:
    return "select_evidence" if state.get("queue") else "aggregate"


def _after_aggregate(state: GradingState) -> str:
    return "human_review" if state.get("needs_review") else "complete"


def build_grading_graph(checkpointer: Any) -> Any:
    graph = StateGraph(GradingState, context_schema=GradingContext)
    # Transient gateway errors inside one criterion are retried by LangGraph;
    # the checkpoint keeps earlier criteria, so a retry costs one call.
    retry = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=_retryable)
    graph.add_node("load_transcript", nodes.load_transcript)
    graph.add_node("plan", nodes.plan)
    graph.add_node("select_evidence", nodes.select_evidence)
    graph.add_node("ground", nodes.ground, retry_policy=retry)
    graph.add_node("score_criterion", nodes.score_criterion, retry_policy=retry)
    graph.add_node("verify_quotes", nodes.verify_quotes)
    graph.add_node("persist_criterion", nodes.persist_criterion)
    graph.add_node("aggregate", nodes.aggregate)
    graph.add_node("human_review", nodes.human_review)
    graph.add_node("apply_decision", nodes.apply_decision)
    graph.add_node("complete", nodes.complete)

    graph.add_edge(START, "load_transcript")
    graph.add_edge("load_transcript", "plan")
    graph.add_conditional_edges(
        "plan", _has_queue, {"select_evidence": "select_evidence", "aggregate": "aggregate"}
    )
    graph.add_edge("select_evidence", "ground")
    graph.add_edge("ground", "score_criterion")
    graph.add_edge("score_criterion", "verify_quotes")
    graph.add_edge("verify_quotes", "persist_criterion")
    graph.add_conditional_edges(
        "persist_criterion",
        _has_queue,
        {"select_evidence": "select_evidence", "aggregate": "aggregate"},
    )
    graph.add_conditional_edges(
        "aggregate", _after_aggregate, {"human_review": "human_review", "complete": "complete"}
    )
    graph.add_edge("human_review", "apply_decision")
    graph.add_edge("apply_decision", "complete")
    graph.add_edge("complete", END)
    return graph.compile(checkpointer=checkpointer, name="grading")


def _retryable(error: Exception) -> bool:
    from app.adapters.gateway.client import GatewayRateLimited, GatewayUnavailable
    from app.adapters.gateway.limiter import SlotTimeout

    return isinstance(error, (GatewayUnavailable, GatewayRateLimited, SlotTimeout))
