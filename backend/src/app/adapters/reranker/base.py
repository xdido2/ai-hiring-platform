"""Reranker contract: (query, documents) -> 0-1 relevance per document.

`instruction` is always a fixed English task description we write (ADR-0013).
Candidate or CV text only ever travels as `documents`, never as the instruction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.adapters.gateway.limiter import Priority


@dataclass(frozen=True)
class RerankHit:
    index: int  # position in the documents list sent
    score: float


class Reranker(Protocol):
    async def rerank(
        self,
        query: str,
        documents: list[str],
        *,
        instruction: str,
        priority: Priority,
        top_n: int | None = None,
    ) -> list[RerankHit]: ...
