"""zehn-rerank (Qwen3-Reranker-4B). Not in the OpenAI SDK, so plain HTTP."""

from __future__ import annotations

from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import Priority
from app.adapters.reranker.base import RerankHit


class ZehnReranker:
    def __init__(self, client: GatewayClient, *, model: str) -> None:
        self._client = client
        self._model = model

    async def rerank(
        self,
        query: str,
        documents: list[str],
        *,
        instruction: str,
        priority: Priority,
        top_n: int | None = None,
    ) -> list[RerankHit]:
        if not documents:
            return []
        body: dict[str, object] = {
            "model": self._model,
            "query": query,
            "documents": documents,
            "instruction": instruction,
        }
        if top_n is not None:
            body["top_n"] = top_n
        response = await self._client.request(
            "POST", "rerank", pool="llm", priority=priority, json_body=body
        )
        return [
            RerankHit(index=int(item["index"]), score=float(item["relevance_score"]))
            for item in response.json().get("results") or []
        ]
