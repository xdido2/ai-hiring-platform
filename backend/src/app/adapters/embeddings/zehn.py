"""zehn-embed (BGE-M3) on the gateway."""

from __future__ import annotations

from app.adapters.embeddings.base import DIMENSIONS, EmbeddingResult
from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import Priority

_BATCH = 64


class ZehnEmbeddings:
    def __init__(self, client: GatewayClient, *, model: str) -> None:
        self._client = client
        self._model = model

    async def embed(self, texts: list[str], *, priority: Priority) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), _BATCH):
            batch = texts[start : start + _BATCH]
            response = await self._client.request(
                "POST",
                "embeddings",
                pool="llm",
                priority=priority,
                json_body={"model": self._model, "input": batch, "encoding_format": "float"},
            )
            payload = response.json()
            # The provider may reorder; `index` is the contract.
            for item in sorted(payload["data"], key=lambda d: d["index"]):
                vector = [float(x) for x in item["embedding"]]
                if len(vector) != DIMENSIONS:
                    raise ValueError(f"expected {DIMENSIONS}-dim embeddings, got {len(vector)}")
                vectors.append(vector)
            tokens += int((payload.get("usage") or {}).get("total_tokens") or 0)
        return EmbeddingResult(
            vectors=vectors, model_label=f"zehnmind:{self._model}", tokens=tokens
        )
