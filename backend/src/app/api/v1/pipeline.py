"""Documents, retrieval, applications, invites, sessions, scorecards, decisions, audit."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from sqlalchemy import select

from app.adapters.gateway.limiter import Priority
from app.api.v1.schemas.pipeline import (
    AbortIn,
    ApplicationOut,
    AuditOut,
    DecisionIn,
    DecisionOut,
    DecisionRecordOut,
    DocumentOut,
    InviteIssuedOut,
    InviteOut,
    OverrideCreatedOut,
    OverrideIn,
    PipelineItemOut,
    PipelinePageOut,
    RecordingOut,
    ScorecardOut,
    SearchHitOut,
    SearchIn,
    SessionOut,
    StageChangeIn,
    TurnOut,
    UploadOut,
)
from app.db.models import AuditLog, Document, GradingRun, InterviewSession
from app.deps import (
    DeciderDep,
    ProvidersDep,
    QueueDep,
    RecruiterDep,
    RedisDep,
    RequestMetaDep,
    SessionDep,
    SettingsDep,
    StaffDep,
)
from app.domain.enums import ApplicationStage, DocumentKind, GradingStatus, TrustLevel
from app.errors import Conflict, NotFound
from app.services import applications as application_service
from app.services import documents as document_service
from app.services import interview_session as sessions
from app.services import invites as invite_service
from app.services import reviews as review_service
from app.services import scorecard as scorecard_service
from app.services.jobs import get_visible_job
from app.services.retrieval import hybrid_search

router = APIRouter()


# ------------------------------------------------------------------ documents


@router.post("/jobs/{job_id}/documents", status_code=status.HTTP_202_ACCEPTED, tags=["documents"])
async def upload_document(
    job_id: uuid.UUID,
    response: Response,
    principal: RecruiterDep,
    db: SessionDep,
    providers: ProvidersDep,
    queue: QueueDep,
    settings: SettingsDep,
    meta: RequestMetaDep,
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocumentKind, Form()] = DocumentKind.reference,
    trust_level: Annotated[TrustLevel, Form()] = TrustLevel.trusted,
) -> UploadOut:
    data = await file.read()
    stored = await document_service.upload_job_document(
        db, providers.storage, queue, settings, principal,
        job_id=job_id, data=data, filename=file.filename or "document", kind=kind, trust_level=trust_level, meta=meta,
    )  # fmt: skip
    if not stored.created:
        response.status_code = (
            status.HTTP_200_OK
        )  # same bytes again: the existing document (FR-B-09)
    return UploadOut(
        document=DocumentOut.model_validate(stored.document), duplicate=not stored.created
    )


@router.get("/jobs/{job_id}/documents", tags=["documents"])
async def list_documents(
    job_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> list[DocumentOut]:
    await get_visible_job(db, principal, job_id)
    rows = (
        await db.execute(
            select(Document).where(Document.job_id == job_id).order_by(Document.created_at)
        )
    ).scalars()
    return [DocumentOut.model_validate(d) for d in rows]


@router.get("/documents/{document_id}", tags=["documents"])
async def get_document(document_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> DocumentOut:
    return DocumentOut.model_validate(
        await document_service.get_visible_document(db, principal, document_id)
    )


@router.get("/documents/{document_id}/download", tags=["documents"])
async def download_document(
    document_id: uuid.UUID,
    principal: StaffDep,
    db: SessionDep,
    providers: ProvidersDep,
    settings: SettingsDep,
) -> dict[str, object]:
    document = await document_service.get_visible_document(db, principal, document_id)
    url = await providers.storage.presigned_get(
        document.storage_bucket, document.storage_key, ttl_sec=settings.presign_ttl_sec,
        download_name=document.filename, content_type="application/octet-stream",  # SEC-15: never rendered inline
    )  # fmt: skip
    return {"url": url, "expires_in": settings.presign_ttl_sec}


@router.post(
    "/documents/{document_id}/reindex", status_code=status.HTTP_202_ACCEPTED, tags=["documents"]
)
async def reindex_document(
    document_id: uuid.UUID, principal: RecruiterDep, db: SessionDep, queue: QueueDep
) -> DocumentOut:
    document = await document_service.get_visible_document(db, principal, document_id)
    await document_service.enqueue_ingestion(queue, document.id)
    return DocumentOut.model_validate(document)


@router.post("/jobs/{job_id}/search", tags=["documents"])
async def search(
    job_id: uuid.UUID,
    body: SearchIn,
    principal: StaffDep,
    db: SessionDep,
    providers: ProvidersDep,
    settings: SettingsDep,
) -> list[SearchHitOut]:
    await get_visible_job(db, principal, job_id)
    hits = await hybrid_search(
        db, providers, settings, query=body.query, priority=Priority.ASSISTANT, job_id=job_id,
        trusted_only=body.trusted_only, rerank=body.rerank,
    )  # fmt: skip
    return [SearchHitOut.model_validate(h, from_attributes=True) for h in hits]


# ------------------------------------------------------------------ applications


@router.get("/jobs/{job_id}/applications", tags=["applications"])
async def pipeline(
    job_id: uuid.UUID,
    principal: StaffDep,
    db: SessionDep,
    stage: ApplicationStage | None = None,
    sort: Annotated[str, Query(pattern="^(score|recent)$")] = "recent",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PipelinePageOut:
    items, next_cursor = await application_service.pipeline(
        db, principal, job_id, stage=stage, sort=sort, cursor=cursor, limit=limit
    )
    return PipelinePageOut(
        items=[
            PipelineItemOut(
                application=ApplicationOut.model_validate(i.application),
                candidate_name=i.candidate_name,
                overall_score=i.overall_score,
                recommendation=i.recommendation,
                rubric_id=i.rubric_id,
                grading_status=i.grading_status,
                session_status=i.session_status,
            )
            for i in items
        ],
        next_cursor=next_cursor,
    )


@router.get("/jobs/{job_id}/stage-counts", tags=["applications"])
async def stage_counts(
    job_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> dict[ApplicationStage, int]:
    """Totals per stage for the pipeline tabs (added for the frontend)."""
    return await application_service.stage_counts(db, principal, job_id)


@router.post(
    "/jobs/{job_id}/applications/import", status_code=status.HTTP_201_CREATED, tags=["applications"]
)
async def import_candidates(
    job_id: uuid.UUID,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
    file: Annotated[UploadFile, File()],
) -> list[ApplicationOut]:
    created = await application_service.import_bulk(db, principal, job_id, await file.read(), meta)
    return [ApplicationOut.model_validate(a) for a in created]


@router.get("/applications/{application_id}", tags=["applications"])
async def get_application(
    application_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> ApplicationOut:
    return ApplicationOut.model_validate(
        await application_service.get_visible_application(db, principal, application_id)
    )


@router.post("/applications/{application_id}/stage", tags=["applications"])
async def change_stage(
    application_id: uuid.UUID,
    body: StageChangeIn,
    principal: RecruiterDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> ApplicationOut:
    application = await application_service.change_stage(
        db, principal, application_id, body.stage, body.reason, meta
    )
    return ApplicationOut.model_validate(application)


@router.post(
    "/applications/{application_id}/invites",
    status_code=status.HTTP_201_CREATED,
    tags=["applications"],
)
async def issue_invite(
    application_id: uuid.UUID,
    principal: RecruiterDep,
    db: SessionDep,
    settings: SettingsDep,
    meta: RequestMetaDep,
) -> InviteIssuedOut:
    invite, token = await invite_service.issue_invite(db, settings, principal, application_id, meta)
    emailed_to = await invite_service.email_invite(db, settings, invite, token)
    return InviteIssuedOut(
        invite=InviteOut.model_validate(invite),
        token=token,
        link=f"/interview/{token}",
        emailed_to=emailed_to,
    )


@router.get("/applications/{application_id}/invites", tags=["applications"])
async def list_invites(
    application_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> list[InviteOut]:
    return [
        InviteOut.model_validate(i)
        for i in await invite_service.list_invites(db, principal, application_id)
    ]


@router.post("/invites/{invite_id}/revoke", tags=["applications"])
async def revoke_invite(
    invite_id: uuid.UUID, principal: RecruiterDep, db: SessionDep, meta: RequestMetaDep
) -> InviteOut:
    return InviteOut.model_validate(
        await invite_service.revoke_invite(db, principal, invite_id, meta)
    )


# ------------------------------------------------------------------ sessions


@router.get("/applications/{application_id}/sessions", tags=["interviews"])
async def list_sessions(
    application_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> list[SessionOut]:
    await application_service.get_visible_application(db, principal, application_id)
    rows = (
        await db.execute(
            select(InterviewSession)
            .where(InterviewSession.application_id == application_id)
            .order_by(InterviewSession.created_at.desc())
        )
    ).scalars()
    return [SessionOut.model_validate(s) for s in rows]


@router.get("/sessions/{session_id}/transcript", tags=["interviews"])
async def transcript(session_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> list[TurnOut]:
    return [
        TurnOut.model_validate(t)
        for t in await scorecard_service.transcript_view(db, principal, session_id)
    ]


@router.get("/sessions/{session_id}/recording", tags=["interviews"])
async def recording(
    session_id: uuid.UUID, principal: StaffDep, db: SessionDep, providers: ProvidersDep, settings: SettingsDep,
    meta: RequestMetaDep,
) -> RecordingOut:  # fmt: skip
    return RecordingOut.model_validate(
        await scorecard_service.recording_url(
            db, providers.storage, settings, principal, session_id, meta
        )
    )


@router.post("/sessions/{session_id}/abort", tags=["interviews"])
async def abort(
    session_id: uuid.UUID, body: AbortIn, principal: RecruiterDep, db: SessionDep, redis: RedisDep, queue: QueueDep,
    meta: RequestMetaDep,
) -> SessionOut:  # fmt: skip
    return SessionOut.model_validate(
        await sessions.abort_session(db, redis, queue, principal, session_id, body.reason, meta)
    )


@router.post(
    "/sessions/{session_id}/grade", status_code=status.HTTP_202_ACCEPTED, tags=["interviews"]
)
async def grade(
    session_id: uuid.UUID, principal: RecruiterDep, db: SessionDep, queue: QueueDep
) -> dict[str, str]:
    """Manual (re)grade: e.g. an abandoned session (EC-N-05) or after a fix.
    Idempotent: an unchanged transcript returns the existing run."""
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise NotFound("session not found")
    await application_service.get_visible_application(db, principal, session.application_id)
    if session.status.value not in ("completed", "abandoned"):
        raise Conflict("only a finished session can be graded")
    await queue.enqueue_job("grade_session", str(session_id), _job_id=f"grade:{session_id}:manual")
    return {"status": "queued"}


@router.post("/grading-runs/{run_id}/retry", status_code=status.HTTP_202_ACCEPTED, tags=["reviews"])
async def retry_run(
    run_id: uuid.UUID, principal: RecruiterDep, db: SessionDep, queue: QueueDep
) -> dict[str, str]:
    """FR-E-10: a failed run is retried without touching the database by hand."""
    run = await db.get(GradingRun, run_id)
    session = await db.get(InterviewSession, run.session_id) if run else None
    if run is None or session is None:
        raise NotFound("grading run not found")
    await application_service.get_visible_application(db, principal, session.application_id)
    if run.status is not GradingStatus.failed:
        raise Conflict(f"only a failed run can be retried (this one is {run.status.value})")
    await queue.enqueue_job(
        "grade_session", str(session.id), _job_id=f"grade:{session.id}:retry:{run.attempt}"
    )
    return {"status": "queued"}


# ------------------------------------------------------------------ scorecards & decisions


@router.get("/applications/{application_id}/scorecard", tags=["reviews"])
async def scorecard(application_id: uuid.UUID, principal: StaffDep, db: SessionDep) -> ScorecardOut:
    return ScorecardOut.model_validate(
        await scorecard_service.scorecard(db, principal, application_id)
    )


@router.post("/applications/{application_id}/decision", tags=["reviews"])
async def decide(
    application_id: uuid.UUID, body: DecisionIn, principal: DeciderDep, db: SessionDep, queue: QueueDep,
    meta: RequestMetaDep,
) -> DecisionOut:  # fmt: skip
    row = await review_service.decide(
        db, queue, principal, application_id, decision=body.decision, reason=body.reason,
        grading_run_id=body.grading_run_id, meta=meta,
    )  # fmt: skip
    return DecisionOut.model_validate(row)


@router.post(
    "/criterion-scores/{score_id}/override", status_code=status.HTTP_201_CREATED, tags=["reviews"]
)
async def override(
    score_id: uuid.UUID,
    body: OverrideIn,
    principal: DeciderDep,
    db: SessionDep,
    meta: RequestMetaDep,
) -> OverrideCreatedOut:
    row = await review_service.override_verdict(
        db, principal, score_id, verdict=body.verdict, reason=body.reason, meta=meta
    )
    return OverrideCreatedOut.model_validate(row)


@router.get("/applications/{application_id}/decision-record", tags=["reviews"])
async def decision_record(
    application_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> DecisionRecordOut:
    return DecisionRecordOut.model_validate(
        await scorecard_service.decision_record(db, principal, application_id)
    )


@router.get("/audit", tags=["audit"])
async def audit_trail(
    principal: StaffDep,
    db: SessionDep,
    entity_type: str,
    entity_id: uuid.UUID,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AuditOut]:
    """Read-only by construction: there is no endpoint that updates or deletes an audit row (FR-F-05)."""
    if entity_type == "application":
        await application_service.get_visible_application(db, principal, entity_id)
    elif entity_type == "job":
        await get_visible_job(db, principal, entity_id)
    elif not principal.sees_all_jobs:
        raise NotFound("not found")
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).scalars()
    return [AuditOut.model_validate(r) for r in rows]
