"""Grading graph state and runtime context (langgraph.md "Grading graph")."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.registry import Providers
from app.config import Settings


class GradingState(TypedDict, total=False):
    run_id: str
    session_id: str
    rubric_id: str
    application_id: str
    job_id: str
    resume_document_id: str | None
    prompt_version: str
    transcript_checksum: str
    scoring_notes: str | None
    pass_threshold: float
    transcript: list[dict[str, Any]]
    criteria: list[dict[str, Any]]
    queue: list[
        str
    ]  # criterion ids still to score; shrinks, so a resume continues where it stopped
    current: dict[str, Any] | None
    scored: list[dict[str, Any]]
    llm_model: str | None
    usage: dict[str, int]
    overall: float | None
    recommendation: str | None
    needs_review: bool
    decision: dict[str, Any] | None


@dataclass(frozen=True)
class GradingContext:
    sessionmaker: async_sessionmaker[AsyncSession]
    providers: Providers
    settings: Settings
