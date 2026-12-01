"""FastAPI dependencies: the DB session, adapters, and the two principals.

The guards live here and are attached at *router* level (api/v1/router.py,
api/candidate/session.py), so a new endpoint inherits them and cannot forget
them (FR-A-03).
"""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import Application, InterviewSession, User
from app.errors import Forbidden, Unauthorized
from app.security.rbac import Action, CandidatePrincipal, StaffPrincipal
from app.security.tokens import InvalidToken, decode, peek_audience


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


def get_providers(request: Request) -> Providers:
    providers: Providers = request.app.state.providers
    return providers


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis
    return redis


def get_queue(request: Request) -> ArqRedis:
    queue: ArqRedis = request.app.state.queue
    return queue


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
ProvidersDep = Annotated[Providers, Depends(get_providers)]
RedisDep = Annotated[Redis, Depends(get_redis)]
QueueDep = Annotated[ArqRedis, Depends(get_queue)]


@dataclass(frozen=True)
class RequestMeta:
    ip: str | None
    user_agent: str | None


def _valid_ip(value: str | None) -> str | None:
    # audit_log.ip is `inet`: an audit write must never fail on a client
    # address that is not an address (a proxy name, a test client).
    try:
        return str(ipaddress.ip_address(value)) if value else None
    except ValueError:
        return None


def get_request_meta(request: Request) -> RequestMeta:
    return RequestMeta(
        ip=_valid_ip(request.client.host if request.client else None),
        user_agent=(request.headers.get("user-agent") or "")[:300] or None,
    )


RequestMetaDep = Annotated[RequestMeta, Depends(get_request_meta)]


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthorized("missing bearer token")
    return token.strip()


async def get_staff(request: Request, db: SessionDep, settings: SettingsDep) -> StaffPrincipal:
    token = _bearer(request)
    if peek_audience(token) == "interview-session":
        # FR-A-01: a candidate credential on a recruiter route is 403, not 401:
        # the caller is authenticated, just not as staff.
        raise Forbidden("this credential cannot access recruiter endpoints")
    try:
        claims = decode(settings, token, audience="staff")
    except InvalidToken:
        raise Unauthorized("invalid or expired token") from None
    user = await db.get(User, claims.subject)
    if user is None or not user.is_active:
        raise Unauthorized("invalid or expired token")
    if user.role.value == "candidate":
        raise Forbidden("this credential cannot access recruiter endpoints")
    # The role comes from the row, never from the token body (SEC-07).
    return StaffPrincipal(user_id=user.id, role=user.role)


StaffDep = Annotated[StaffPrincipal, Depends(get_staff)]


def require(action: Action):  # type: ignore[no-untyped-def]
    async def guard(principal: StaffDep) -> StaffPrincipal:
        if not principal.can(action):
            raise Forbidden(f"role {principal.role.value} may not {action} here")
        return principal

    return guard


RecruiterDep = Annotated[StaffPrincipal, Depends(require("write"))]
DeciderDep = Annotated[StaffPrincipal, Depends(require("decide"))]


async def get_candidate(
    request: Request, db: SessionDep, settings: SettingsDep
) -> CandidatePrincipal:
    token = _bearer(request)
    if peek_audience(token) == "staff":
        raise Forbidden("staff credentials cannot act as a candidate")
    try:
        claims = decode(settings, token, audience="interview-session")
    except InvalidToken:
        raise Unauthorized("invalid or expired session credential") from None
    return await resolve_candidate(db, claims.subject)


async def resolve_candidate(db: AsyncSession, session_id: uuid.UUID) -> CandidatePrincipal:
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise Unauthorized("invalid or expired session credential")
    application = await db.get(Application, session.application_id)
    if application is None:
        raise Unauthorized("invalid or expired session credential")
    return CandidatePrincipal(
        user_id=application.candidate_user_id,
        session_id=session.id,
        application_id=application.id,
    )


CandidateDep = Annotated[CandidatePrincipal, Depends(get_candidate)]
