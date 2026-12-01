"""Invite tokens (FR-C-04, NFR-11).

256 bits from the OS CSPRNG (secrets), so ≥128 bits with room to spare and
never sequential. Only the sha256 is stored; the raw token is shown once.
sha256 rather than argon2 is right here: the token has 256 bits of entropy,
so there is nothing for a slow hash to protect, and lookup must be by hash.
"""

from __future__ import annotations

import hashlib
import secrets


def new_invite_token() -> str:
    return secrets.token_urlsafe(32)


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
