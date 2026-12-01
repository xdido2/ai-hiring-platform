"""JWTs for two audiences that must never be interchangeable (SEC-08).

- `staff`: recruiters and hiring managers, short-lived (FR-A-04).
- `interview-session`: what an invite is exchanged for (FR-C-05). Its subject
  is a session id, not a user, so it can open exactly one interview and
  nothing else. It is the only credential the WebSocket accepts.

The role inside a staff token is a hint for logs only: permissions come from
the database row on every request (SEC-07), so a demoted user loses access
immediately rather than when the token expires.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Literal

import jwt

from app.config import Settings

Audience = Literal["staff", "interview-session"]
ISSUER = "ai-hiring-platform"


@dataclass(frozen=True)
class TokenClaims:
    subject: uuid.UUID
    audience: Audience
    expires_at: int


class InvalidToken(Exception):
    pass


def _encode(settings: Settings, *, subject: uuid.UUID, audience: Audience, ttl_sec: int) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(subject),
            "aud": audience,
            "iss": ISSUER,
            "iat": now,
            "exp": now + ttl_sec,
            "jti": uuid.uuid4().hex,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def issue_staff_token(settings: Settings, user_id: uuid.UUID) -> str:
    return _encode(
        settings, subject=user_id, audience="staff", ttl_sec=settings.access_token_ttl_sec
    )


def issue_session_token(settings: Settings, session_id: uuid.UUID, *, ttl_sec: int) -> str:
    return _encode(settings, subject=session_id, audience="interview-session", ttl_sec=ttl_sec)


def decode(settings: Settings, token: str, *, audience: Audience) -> TokenClaims:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            # Always an explicit algorithm list: without it, the classic
            # algorithm-confusion hole (reading-list.md 1.2).
            algorithms=[settings.jwt_algorithm],
            audience=audience,
            issuer=ISSUER,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
        return TokenClaims(uuid.UUID(claims["sub"]), audience, int(claims["exp"]))
    except (jwt.PyJWTError, ValueError, KeyError) as error:
        raise InvalidToken(type(error).__name__) from None


def peek_audience(token: str) -> str | None:
    """Which audience a token claims, unverified. Only used to pick which
    verification to run; the verified decode is what grants anything."""
    try:
        aud = jwt.decode(token, options={"verify_signature": False}).get("aud")
    except jwt.PyJWTError:
        return None
    return aud if isinstance(aud, str) else None
