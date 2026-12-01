"""Embeddings contract: many texts per call, 1024-dim vectors (BGE-M3, ADR-0013).

Batched from the first version (build-order.md phase 5): embeddings draw from
the gateway's shared `llm` pool, so one call per chunk would compete with a
live interview for no reason.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.adapters.gateway.limiter import Priority

DIMENSIONS = 1024


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model_label: str  # stored as embedding_model, "provider:model"
    tokens: int


class Embeddings(Protocol):
    async def embed(self, texts: list[str], *, priority: Priority) -> EmbeddingResult: ...
