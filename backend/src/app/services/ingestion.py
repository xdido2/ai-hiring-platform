"""Worker side of ingestion: parse -> sanitize -> chunk -> embed -> index.

Idempotent by construction (FR-B-09, NFR-08):
- an `indexed` document is a no-op;
- chunks are replaced wholesale per document, keyed (document_id, chunk_index);
- embedding only touches chunks whose vector is NULL or from an older version.
A redelivered job therefore writes nothing twice.

Failure handling (FR-B-10): a parse failure is permanent and ends in `failed`
with a human-readable reason. A gateway failure is transient: the document
stays `indexing` and the job raises, so ARQ retries it with backoff.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import Application, Document, DocumentChunk
from app.domain.documents.chunking import Page, chunk_pages
from app.domain.documents.sanitation import sanitize
from app.domain.enums import DocumentKind, DocumentStatus, TrustLevel
from app.domain.text.language import guess_language
from app.domain.text.normalize import for_search
from app.services.parsing import ParseError, parse

log = logging.getLogger("app.ingestion")


async def ingest_document(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    document_id: uuid.UUID,
) -> DocumentStatus:
    async with sessionmaker() as db:
        document = await db.get(Document, document_id, with_for_update=True)
        if document is None:
            log.warning("ingest: document vanished", extra={"document_id": str(document_id)})
            return DocumentStatus.failed
        if document.status is DocumentStatus.failed:
            return DocumentStatus.failed
        if document.status is DocumentStatus.indexed:
            # Indexed already, but a resume's analysis may have failed on the
            # gateway after indexing: a redelivered job finishes that part only.
            kind = document.kind
            await db.rollback()
            if kind is DocumentKind.resume:
                await _analyze_if_pending(sessionmaker, providers, settings, document_id)
            return DocumentStatus.indexed

        if document.status in (
            DocumentStatus.uploaded,
            DocumentStatus.parsing,
            DocumentStatus.parsed,
        ):
            document.status = DocumentStatus.parsing
            await db.commit()
            data = await providers.storage.get(document.storage_bucket, document.storage_key)
            try:
                pages = parse(
                    data,
                    document.mime_type,
                    max_pages=settings.pdf_max_pages,
                    max_docx_bytes=settings.docx_max_uncompressed_bytes,
                    max_chars=settings.parsed_text_max_chars,
                )
            except ParseError as error:
                document.status = DocumentStatus.failed
                document.error = str(error)
                await db.commit()
                log.info("ingest: parse failed", extra={"document_id": str(document.id)})
                return DocumentStatus.failed

            untrusted = document.trust_level is TrustLevel.untrusted
            reports: list[str] = []
            clean_pages: list[Page] = []
            for page in pages:
                result = sanitize(page.text, untrusted=untrusted)
                clean_pages.append(Page(page.number, for_search(result.text)))
                if (report := result.report()) is not None:
                    reports.append(f"page {page.number}: {report}")
            chunks = chunk_pages(
                clean_pages,
                target_tokens=settings.chunk_target_tokens,
                overlap_ratio=settings.chunk_overlap_ratio,
            )
            # Replace, never append: re-chunking is idempotent.
            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            db.add_all(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=chunk.index,
                    content=chunk.content,
                    token_count=chunk.token_count,
                    page_from=chunk.page_from,
                    page_to=chunk.page_to,
                    section_path=chunk.section_path,
                )
                for chunk in chunks
            )
            document.page_count = len(pages)
            document.detected_language = guess_language(" ".join(p.text for p in clean_pages))
            document.sanitation_report = "\n".join(reports) or None
            document.status = DocumentStatus.indexing
            await db.commit()

        await _embed_pending(db, providers, settings, document.id)
        document.status = DocumentStatus.indexed
        document.indexed_at = datetime.now(UTC)
        document.error = None
        await db.commit()
        log.info("ingest: indexed", extra={"document_id": str(document.id)})
        kind = document.kind

    if kind is DocumentKind.resume:
        await _analyze_if_pending(sessionmaker, providers, settings, document_id)
    return DocumentStatus.indexed


async def _analyze_if_pending(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    document_id: uuid.UUID,
) -> None:
    from app.services.cv_analysis import analyze_resume

    async with sessionmaker() as db:
        application = await application_for_resume(db, document_id)
        if application is None or application.cv_profile is not None:
            return
    await analyze_resume(sessionmaker, providers, settings, document_id)


async def _embed_pending(
    db: AsyncSession, providers: Providers, settings: Settings, document_id: uuid.UUID
) -> None:
    rows = (
        await db.execute(
            select(DocumentChunk.id, DocumentChunk.content, DocumentChunk.section_path)
            .where(
                DocumentChunk.document_id == document_id,
                (DocumentChunk.embedding.is_(None))
                | (DocumentChunk.embedding_version != settings.embedding_version),
            )
            .order_by(DocumentChunk.chunk_index)
        )
    ).all()
    if not rows:
        return
    # The breadcrumb goes into the embedded text too: it is context the chunk
    # body alone does not carry.
    texts = [f"{section}\n{content}" if section else content for _, content, section in rows]
    result = await providers.embeddings.embed(texts, priority=Priority.WORKER)
    for (chunk_id, _, _), vector in zip(rows, result.vectors, strict=True):
        await db.execute(
            update(DocumentChunk)
            .where(DocumentChunk.id == chunk_id)
            .values(
                embedding=vector,
                embedding_model=result.model_label,
                embedding_version=settings.embedding_version,
            )
        )


async def application_for_resume(db: AsyncSession, document_id: uuid.UUID) -> Application | None:
    result = await db.execute(
        select(Application).where(Application.resume_document_id == document_id)
    )
    return result.scalar_one_or_none()
