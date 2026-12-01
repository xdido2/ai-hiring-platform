"""Declarative base. The most consequential twelve lines of the schema.

The naming convention has to exist before migration #1 (build-order.md,
phase 1 trap): without it Postgres invents constraint names, Alembic
autogenerate cannot match them against the models, and every later migration
that touches a constraint needs the generated name looked up by hand.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, MetaData, Numeric, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # Server-generated values (ids, created_at, onupdate updated_at) come back
    # through RETURNING on the INSERT/UPDATE itself. Without it they are
    # expired after flush, and the next read is a lazy load, which async
    # SQLAlchemy refuses with MissingGreenlet.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    # One mapping for the types every table uses, so a model never spells
    # `DateTime(timezone=True)` by hand and gets it wrong once (NFR-18).
    type_annotation_map = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
        uuid.UUID: UUID(as_uuid=True),
        Decimal: Numeric(),
        dict[str, Any]: JSONB(none_as_null=True),
        list[Any]: JSONB(none_as_null=True),
    }


def uuid_pk() -> Mapped[uuid.UUID]:
    # gen_random_uuid() is core since Postgres 13: no pgcrypto. Random, not
    # sequential, because ids appear in URLs (SEC-03).
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def created_at() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


def updated_at() -> Mapped[datetime]:
    return mapped_column(server_default=func.now(), onupdate=func.now())
