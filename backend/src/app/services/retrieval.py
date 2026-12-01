"""Hybrid retrieval: pgvector + Postgres full text, fused by RRF, then reranked.

Two SQL queries and one rerank call (stack.md §7: no LangChain retriever for
this). Reciprocal rank fusion needs ranks, not scores, so the cosine distance
and ts_rank never have to be put on one scale.

Trust is a filter, not a convention (FR-B-12): grading-time retrieval passes
`trusted_only=True`, and a claim planted in a resume cannot come back as
reference support because resume rows are `untrusted` for their whole life.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, and_, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import Document, DocumentChunk
from app.domain.enums import DocumentKind, DocumentStatus, TrustLevel
from app.domain.text.normalize import tokens

REFERENCE_INSTRUCTION = (
    "Given a claim or question from a technical job interview, find passages from the job's "
    "reference material that support, contradict or explain it."
)
ASSISTANT_INSTRUCTION = (
    "Given a recruiter's question about job candidates, find interview answers or CV excerpts "
    "that answer it."
)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    section_path: str | None
    page_from: int | None
    page_to: int | None
    kind: DocumentKind
    trust_level: TrustLevel
    score: float  # rerank score (0-1) when reranked, else the RRF score
    rank: int


def _or_tsquery(query: str) -> str | None:
    words = [w for w in tokens(query) if len(w) > 1 and re.fullmatch(r"[\w']+", w)]
    if not words:
        return None
    # OR, not websearch's AND: the keyword half exists to catch exact terms
    # (PostgreSQL, Alembic) that embeddings blur, and AND would lose recall.
    return " | ".join(sorted({w.replace("'", "") for w in words if w.replace("'", "")}))


def _filtered(
    query: Select[Any],
    *,
    job_id: uuid.UUID | None,
    document_ids: Sequence[uuid.UUID] | None,
    kinds: Sequence[DocumentKind] | None,
    trusted_only: bool,
) -> Select[Any]:
    conditions = [Document.status == DocumentStatus.indexed]
    if job_id is not None:
        conditions.append(Document.job_id == job_id)
    if document_ids is not None:
        conditions.append(Document.id.in_(list(document_ids)))
    if kinds:
        conditions.append(Document.kind.in_(list(kinds)))
    if trusted_only:
        conditions.append(Document.trust_level == TrustLevel.trusted)
    return query.join(Document, Document.id == DocumentChunk.document_id).where(and_(*conditions))


async def hybrid_search(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    *,
    query: str,
    priority: Priority,
    job_id: uuid.UUID | None = None,
    document_ids: Sequence[uuid.UUID] | None = None,
    kinds: Sequence[DocumentKind] | None = None,
    trusted_only: bool = False,
    rerank: bool | None = None,
    instruction: str = REFERENCE_INSTRUCTION,
    keep: int | None = None,
) -> list[RetrievedChunk]:
    if job_id is None and document_ids is None:
        raise ValueError("retrieval must be scoped to a job or to explicit documents")
    use_rerank = settings.rerank_enabled if rerank is None else rerank
    k = settings.retrieval_top_k

    vector = (await providers.embeddings.embed([query], priority=priority)).vectors[0]
    # pgvector >= 0.8: keep scanning the HNSW graph until enough rows pass the
    # filter, instead of filtering a fixed candidate list down to nothing.
    await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    vector_rows = (
        (
            await db.execute(
                _filtered(
                    select(DocumentChunk.id),
                    job_id=job_id,
                    document_ids=document_ids,
                    kinds=kinds,
                    trusted_only=trusted_only,
                )
                .where(DocumentChunk.embedding.is_not(None))
                .order_by(DocumentChunk.embedding.cosine_distance(vector))
                .limit(k)
            )
        )
        .scalars()
        .all()
    )

    keyword_rows: Sequence[Any] = []
    tsquery = _or_tsquery(query)
    if tsquery:
        ts = func.to_tsquery(literal_column("'simple'"), tsquery)
        keyword_rows = (
            (
                await db.execute(
                    _filtered(
                        select(DocumentChunk.id),
                        job_id=job_id,
                        document_ids=document_ids,
                        kinds=kinds,
                        trusted_only=trusted_only,
                    )
                    .where(DocumentChunk.content_tsv.op("@@")(ts))
                    .order_by(func.ts_rank(DocumentChunk.content_tsv, ts).desc())
                    .limit(k)
                )
            )
            .scalars()
            .all()
        )

    fused: dict[uuid.UUID, float] = {}
    for ranked in (vector_rows, keyword_rows):
        for rank, chunk_id in enumerate(ranked):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (settings.rrf_k + rank + 1)
    ordered = sorted(fused, key=lambda cid: -fused[cid])[:k]
    if not ordered:
        return []

    rows = (
        await db.execute(
            select(DocumentChunk, Document.kind, Document.trust_level)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(ordered))
        )
    ).all()
    by_id = {chunk.id: (chunk, kind, trust) for chunk, kind, trust in rows}
    candidates = [by_id[cid] for cid in ordered if cid in by_id]
    limit = keep or settings.rerank_keep

    if use_rerank:
        hits = await providers.reranker.rerank(
            query,
            [c.content for c, _, _ in candidates],
            instruction=instruction,
            priority=priority,
        )
        results = [
            _to_result(candidates[hit.index], hit.score, rank)
            for rank, hit in enumerate(h for h in hits if h.score >= settings.rerank_cutoff)
        ][:limit]
    else:
        results = [_to_result(c, fused[c[0].id], rank) for rank, c in enumerate(candidates)][:limit]
    return results


def _to_result(
    row: tuple[DocumentChunk, DocumentKind, TrustLevel], score: float, rank: int
) -> RetrievedChunk:
    chunk, kind, trust = row
    return RetrievedChunk(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        content=chunk.content,
        section_path=chunk.section_path,
        page_from=chunk.page_from,
        page_to=chunk.page_to,
        kind=kind,
        trust_level=trust,
        score=round(float(score), 4),
        rank=rank,
    )
