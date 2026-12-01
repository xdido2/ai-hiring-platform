"""Deterministic reranker: share of query words present in the document."""

from __future__ import annotations

from app.adapters.gateway.limiter import Priority
from app.adapters.reranker.base import RerankHit
from app.domain.text.normalize import tokens


class FakeReranker:
    def __init__(self) -> None:
        self.calls = 0

    async def rerank(
        self,
        query: str,
        documents: list[str],
        *,
        instruction: str,
        priority: Priority,
        top_n: int | None = None,
    ) -> list[RerankHit]:
        self.calls += 1
        query_words = {w for w in tokens(query) if len(w) > 2}
        hits = []
        for index, document in enumerate(documents):
            words = set(tokens(document))
            score = len(query_words & words) / max(1, len(query_words))
            hits.append(RerankHit(index=index, score=round(score, 4)))
        hits.sort(key=lambda h: (-h.score, h.index))
        return hits[:top_n] if top_n else hits
