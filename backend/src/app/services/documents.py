"""Document upload: limit -> sniff -> checksum -> dedupe -> store -> enqueue.

Synchronous part only (the request): the bytes are validated and stored and a
row is written; parsing, chunking and embedding happen in the worker
(services/ingestion.py), because embedding is a gateway call that can wait for
a slot or fail and must not hold a request open (build-order.md phase 5).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage.base import ObjectStorage
from app.config import Settings
from app.db.models import Document
from app.deps import RequestMeta
from app.domain.enums import DocumentKind, JobStatus, TrustLevel
from app.errors import Conflict, NotFound, PayloadTooLarge, Unprocessable, UnsupportedMediaType
from app.security.rbac import StaffPrincipal
from app.services import audit
from app.services.jobs import get_visible_job, visible_jobs
from app.services.parsing import EXTENSIONS, UnsupportedType, sniff


@dataclass(frozen=True)
class StoredDocument:
    document: Document
    created: bool  # False when the same bytes were already uploaded (FR-B-09)


def validate_bytes(data: bytes, *, limit: int) -> tuple[str, str]:
    """(mime, sha256). Raises 413 / 415 before anything is written."""
    if len(data) > limit:
        raise PayloadTooLarge(f"file is larger than {limit // (1024 * 1024)} MB")
    if not data:
        raise Unprocessable("file is empty")
    try:
        mime = sniff(data)
    except UnsupportedType as error:
        raise UnsupportedMediaType(f"only PDF, DOCX or TXT files are accepted: {error}") from None
    return mime, hashlib.sha256(data).hexdigest()


async def store_document(
    db: AsyncSession,
    storage: ObjectStorage,
    settings: Settings,
    *,
    data: bytes,
    filename: str,
    kind: DocumentKind,
    trust_level: TrustLevel,
    job_id: uuid.UUID | None,
    uploaded_by: uuid.UUID,
    limit: int,
) -> StoredDocument:
    mime, checksum = validate_bytes(data, limit=limit)
    existing_query = select(Document).where(
        Document.checksum_sha256 == checksum, Document.kind == kind
    )
    if kind is DocumentKind.resume:
        existing_query = existing_query.where(Document.uploaded_by == uploaded_by)
    else:
        existing_query = existing_query.where(Document.job_id == job_id)
    existing = (await db.execute(existing_query)).scalar_one_or_none()
    if existing is not None:
        return StoredDocument(existing, created=False)

    # The key is ours; the candidate-controlled filename never reaches the
    # object store path (SEC-21).
    key = f"{kind.value}/{uuid.uuid4()}.{EXTENSIONS[mime]}"
    await storage.put(settings.bucket_documents, key, data, mime)
    document = Document(
        kind=kind,
        job_id=job_id,
        uploaded_by=uploaded_by,
        filename=filename[:255] or "upload",
        mime_type=mime,
        size_bytes=len(data),
        storage_bucket=settings.bucket_documents,
        storage_key=key,
        checksum_sha256=checksum,
        trust_level=trust_level,
    )
    db.add(document)
    await db.flush()
    return StoredDocument(document, created=True)


async def enqueue_ingestion(queue: ArqRedis, document_id: uuid.UUID) -> None:
    # A deterministic job id: enqueueing the same document twice while the
    # first job is pending is a no-op in ARQ (NFR-08 is handled in the job too).
    await queue.enqueue_job("ingest_document", str(document_id), _job_id=f"ingest:{document_id}")


async def upload_job_document(
    db: AsyncSession,
    storage: ObjectStorage,
    queue: ArqRedis,
    settings: Settings,
    principal: StaffPrincipal,
    *,
    job_id: uuid.UUID,
    data: bytes,
    filename: str,
    kind: DocumentKind,
    trust_level: TrustLevel,
    meta: RequestMeta,
) -> StoredDocument:
    job = await get_visible_job(db, principal, job_id)
    if job.status is JobStatus.closed:
        raise Conflict("a closed job cannot receive documents")
    if kind is DocumentKind.resume:
        raise Unprocessable("resumes arrive through applications, not as job documents")
    stored = await store_document(
        db,
        storage,
        settings,
        data=data,
        filename=filename,
        kind=kind,
        trust_level=trust_level,
        job_id=job.id,
        uploaded_by=principal.user_id,
        limit=settings.reference_max_bytes,
    )
    if stored.created:
        audit.record(
            db,
            actor=principal,
            action="document.uploaded",
            entity_type="document",
            entity_id=stored.document.id,
            payload={"kind": kind.value, "trust_level": trust_level.value, "bytes": len(data)},
            meta=meta,
        )
        await db.commit()
        await enqueue_ingestion(queue, stored.document.id)
    return stored


async def get_visible_document(
    db: AsyncSession, principal: StaffPrincipal, document_id: uuid.UUID
) -> Document:
    from app.db.models import Application, Job

    job_ids = visible_jobs(principal).with_only_columns(Job.id)
    document = await db.get(Document, document_id)
    if document is None:
        raise NotFound("document not found")
    if document.job_id is not None:
        allowed = (await db.execute(job_ids.where(Job.id == document.job_id))).first() is not None
    else:  # a resume: visible through the application it belongs to
        allowed = (
            await db.execute(
                select(Application.id).where(
                    Application.resume_document_id == document.id, Application.job_id.in_(job_ids)
                )
            )
        ).first() is not None
    if not allowed:
        raise NotFound("document not found")
    return document
