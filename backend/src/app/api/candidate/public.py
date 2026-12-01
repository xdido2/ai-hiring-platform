"""Candidate endpoints that need no credential: apply, resolve an invite,
exchange it for a session credential. Rate-limited per IP (SEC-24), and
none of them spends AI budget in the request."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from pydantic import EmailStr

from app.api.candidate.schemas import (
    ApplicationReceiptOut,
    InviteIn,
    InvitePreflightOut,
    JobPublicOut,
    SessionStartIn,
    SessionStartOut,
)
from app.db.models import Job
from app.deps import ProvidersDep, QueueDep, RedisDep, RequestMetaDep, SessionDep, SettingsDep
from app.domain.enums import JobStatus
from app.errors import NotFound
from app.security.ratelimit import hit
from app.services import applications as application_service
from app.services import interview_session as sessions

router = APIRouter(tags=["candidate"])

# Listed so the route-enumeration test (FR-A-03) can tell "public by design"
# from "forgot the guard".
PUBLIC_PATHS = {
    "/candidate/jobs/{job_id}",
    "/candidate/applications",
    "/candidate/invites/resolve",
    "/candidate/sessions",
}


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/jobs/{job_id}")
async def public_job(job_id: uuid.UUID, db: SessionDep) -> JobPublicOut:
    job = await db.get(Job, job_id)
    if job is None or job.status is not JobStatus.open:
        raise NotFound("job not found")
    return JobPublicOut(
        id=job.id,
        title=job.title,
        description=job.description,
        interview_language=job.interview_language,
        interview_mode=job.interview_mode,
        max_duration_min=max(1, job.max_duration_sec // 60),
    )


@router.post("/applications", status_code=status.HTTP_202_ACCEPTED)
async def apply(
    request: Request,
    db: SessionDep,
    providers: ProvidersDep,
    queue: QueueDep,
    redis: RedisDep,
    settings: SettingsDep,
    job_id: Annotated[uuid.UUID, Form()],
    email: Annotated[EmailStr, Form()],
    full_name: Annotated[str, Form(min_length=1, max_length=200)],
    cv: Annotated[UploadFile, File()],
) -> ApplicationReceiptOut:
    await hit(
        redis,
        bucket="apply:ip",
        key=_ip(request),
        limit=settings.apply_rate_per_ip_per_hour,
        window_sec=3600,
    )
    await hit(
        redis,
        bucket="apply:job",
        key=f"{job_id}",
        limit=settings.apply_rate_per_ip_per_hour * 25,
        window_sec=3600,
    )
    # The body limit middleware already refused anything past the CV limit
    # while it was still arriving (NFR-09); this read is bounded by it.
    data = await cv.read()
    result = await application_service.apply(
        db,
        providers.storage,
        queue,
        settings,
        job_id=job_id,
        email=str(email),
        full_name=full_name.strip(),
        cv=data,
        filename=cv.filename or "cv",
    )
    return ApplicationReceiptOut(
        application_id=result.application.id, job_title=result.job.title, status="received"
    )


@router.post("/invites/resolve")
async def resolve_invite(
    body: InviteIn, request: Request, db: SessionDep, redis: RedisDep
) -> InvitePreflightOut:
    # The token travels in the body, never in a query string (security §4),
    # so it does not end up in proxy or access logs.
    await hit(redis, bucket="invite", key=_ip(request), limit=60, window_sec=3600)
    return InvitePreflightOut.model_validate(await sessions.preflight(db, body.token))


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def start_session(
    body: SessionStartIn,
    request: Request,
    db: SessionDep,
    redis: RedisDep,
    providers: ProvidersDep,
    settings: SettingsDep,
    meta: RequestMetaDep,
) -> SessionStartOut:
    await hit(redis, bucket="invite", key=_ip(request), limit=60, window_sec=3600)
    result = await sessions.start_session(
        db,
        redis,
        providers,
        settings,
        token=body.token,
        consent=body.consent,
        mode=body.mode,
        language=body.language,
        meta=meta,
    )
    return SessionStartOut(
        session_id=result.session_id,
        session_token=result.token,
        expires_in=result.token_ttl_sec,
        ws_url="/ws/interview",
        resumed=result.resumed,
        mode=result.mode,
    )
