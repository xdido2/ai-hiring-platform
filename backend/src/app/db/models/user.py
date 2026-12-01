"""`users`: one table for every person, with a role (schema.dbml view 1).

Candidate/recruiter separation is enforced by separate API modules and
response schemas (code-layout.md rule 4), not by splitting this table.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Text, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk
from app.db.models.enums import UserRole, pg_enum


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    # citext: Ivan@x.com and ivan@x.com cannot become two accounts.
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    # NULL for invite-only candidates: nothing to leak for most rows (FR-A-04).
    password_hash: Mapped[str | None] = mapped_column(Text)
    role: Mapped[UserRole] = mapped_column(pg_enum(UserRole, "user_role"))
    full_name: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text, server_default=text("'en'"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
