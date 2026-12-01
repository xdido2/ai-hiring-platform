"""LLM contract: chat completion, optionally streamed, optionally schema-bound.

The result reports the model that *answered*, not the one requested: a
request for glm-5.3-flash came back as glm-5.2-private (ADR-0012, FAIR-15), so
`model` is what gets stored in `grading_runs.llm_model`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.adapters.gateway.limiter import Priority

Role = Literal["system", "user", "assistant"]
ReasoningEffort = Literal["low", "high", "max"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class JsonSchema:
    name: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str | None


@dataclass(frozen=True)
class LLMDelta:
    """One streamed piece. The last item carries `final` with usage and model."""

    text: str
    final: LLMResult | None = None


class LLM(Protocol):
    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 1024,
        temperature: float | None = None,
        json_schema: JsonSchema | None = None,
        reasoning_effort: ReasoningEffort | None = None,
        seed: int | None = None,
    ) -> LLMResult: ...

    def stream(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 512,
        temperature: float | None = None,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> AsyncIterator[LLMDelta]: ...
