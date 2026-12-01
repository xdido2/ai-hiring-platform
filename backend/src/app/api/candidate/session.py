"""Candidate endpoints behind the session credential.

The guard is a *router-level* dependency (FR-A-03): every endpoint added to
this router inherits it, and a test enumerates the routes to prove it.
Anything that is not the caller's own is 404, never 403 (FR-A-02).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.api.candidate.schemas import STAGE_LABEL, CandidateStatusOut
from app.db.models import Application, InterviewSession
from app.deps import CandidateDep, SessionDep, get_candidate
from app.domain.enums import LIVE_SESSION_STATUSES
from app.errors import NotFound

router = APIRouter(tags=["candidate"], dependencies=[Depends(get_candidate)])


async def _own_status(
    db: SessionDep, principal: CandidateDep, session_id: uuid.UUID
) -> CandidateStatusOut:
    session = await db.get(InterviewSession, session_id)
    application = await db.get(Application, session.application_id) if session else None
    if session is None or application is None or application.candidate_user_id != principal.user_id:
        raise NotFound("not found")
    return CandidateStatusOut(
        session_id=session.id,
        status=STAGE_LABEL[application.stage],
        mode=session.effective_mode,
        ended=session.status not in LIVE_SESSION_STATUSES,
    )


@router.get("/me/status")
async def my_status(db: SessionDep, principal: CandidateDep) -> CandidateStatusOut:
    return await _own_status(db, principal, principal.session_id)


@router.get("/sessions/{session_id}")
async def my_session(
    session_id: uuid.UUID, db: SessionDep, principal: CandidateDep
) -> CandidateStatusOut:
    if session_id != principal.session_id:
        raise NotFound("not found")  # someone else's session: 404, no existence hint
    return await _own_status(db, principal, session_id)
