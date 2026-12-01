"""The graph's state schema is the domain's InterviewState, unchanged.

Kept as its own module so graphs/ reads like langgraph.md (state, nodes,
graph) while the definition stays in domain/, testable without LangGraph.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.adapters.llm.base import LLM
from app.domain.interview.state import InterviewState

__all__ = ["InterviewContext", "InterviewState"]


@dataclass(frozen=True)
class InterviewContext:
    """Per-run dependencies, passed as LangGraph runtime context, never stored
    in the checkpoint."""

    llm: LLM
    llm_retries: int = 2
    # Set by the session service on barge-in: the speaking node stops reading
    # the LLM stream (closing the HTTP stream cancels the call in flight),
    # finishes normally with what it has, and the checkpoint stays consistent.
    stop_event: asyncio.Event | None = None
