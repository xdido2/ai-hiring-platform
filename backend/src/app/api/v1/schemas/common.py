"""Shared schema base. ADR-0001: a handler returns one of these, never a
db/models class, so what reaches the wire is an explicit, audience-specific
field list."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")
