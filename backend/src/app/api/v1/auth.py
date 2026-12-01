"""Recruiter login and /me (FR-A-04). Candidates never log in: invite only."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import select

from app.api.v1.schemas.common import In, Out
from app.db.models import User
from app.deps import RedisDep, SessionDep, SettingsDep, StaffDep
from app.domain.enums import UserRole
from app.errors import Unauthorized
from app.security.password import hash_password, needs_rehash, verify_password
from app.security.ratelimit import hit
from app.security.tokens import issue_staff_token

# No router-level guard on this one router: login is how a guard is obtained.
public_router = APIRouter(prefix="/auth", tags=["auth"])
router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(In):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105  (an OAuth token type, not a secret)
    expires_in: int


class MeOut(Out):
    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    locale: str


@public_router.post("/login")
async def login(
    body: LoginIn, request: Request, db: SessionDep, settings: SettingsDep, redis: RedisDep
) -> TokenOut:
    await hit(
        redis,
        bucket="login",
        key=request.client.host if request.client else "unknown",
        limit=settings.login_rate_per_ip_per_min,
        window_sec=60,
    )
    user = (await db.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    hashed = user.password_hash if user else None
    ok = verify_password(hashed, body.password)
    # One generic message for every failure (SEC-23): no account enumeration.
    if user is None or not ok or not user.is_active or user.role is UserRole.candidate:
        raise Unauthorized("invalid email or password")
    if hashed and needs_rehash(hashed):
        user.password_hash = hash_password(body.password)
        await db.commit()
    return TokenOut(
        access_token=issue_staff_token(settings, user.id), expires_in=settings.access_token_ttl_sec
    )


@router.get("/me")
async def me(principal: StaffDep, db: SessionDep) -> MeOut:
    user = await db.get(User, principal.user_id)
    return MeOut.model_validate(user)
