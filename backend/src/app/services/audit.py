"""Audit writes (FR-F-04). One call per audited action, inside the action's
own transaction, so an action and its audit row commit or fail together."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog
from app.db.models.enums import UserRole
from app.deps import RequestMeta
from app.security.rbac import CandidatePrincipal, StaffPrincipal

Actor = StaffPrincipal | CandidatePrincipal | None


def record(
    db: AsyncSession,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    payload: dict[str, Any] | None = None,
    meta: RequestMeta | None = None,
) -> None:
    if isinstance(actor, StaffPrincipal):
        actor_id, role = actor.user_id, actor.role
    elif isinstance(actor, CandidatePrincipal):
        actor_id, role = actor.user_id, UserRole.candidate
    else:
        actor_id, role = None, None  # system action: a NULL actor is meaningful
    db.add(
        AuditLog(
            actor_user_id=actor_id,
            actor_role=role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=payload,
            ip=meta.ip if meta else None,
            user_agent=meta.user_agent if meta else None,
        )
    )
