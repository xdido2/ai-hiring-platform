"""Deterministic 1024-dim embeddings: hashed bag of normalized words.

Texts sharing words get a positive cosine, unrelated texts ~0. Good enough to
make retrieval tests mean something, and identical on every run.
"""

from __future__ import annotations

import hashlib
import math

from app.adapters.embeddings.base import DIMENSIONS, EmbeddingResult
from app.adapters.gateway.limiter import Priority
from app.domain.text.normalize import tokens


def fake_vector(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for token in tokens(text):
        digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "little") % DIMENSIONS
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


class FakeEmbeddings:
    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str], *, priority: Priority) -> EmbeddingResult:
        self.calls += 1
        return EmbeddingResult(
            vectors=[fake_vector(text) for text in texts],
            model_label="fake:embed",
            tokens=sum(len(t) // 4 for t in texts),
        )
