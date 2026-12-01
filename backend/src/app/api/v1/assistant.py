"""Recruiter assistant chat (FR-G-05). The voice mode (FR-G-06) is out of scope."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.v1.schemas.pipeline import (
    AskIn,
    ConversationIn,
    ConversationOut,
    MessageOut,
)
from app.deps import ProvidersDep, SessionDep, SettingsDep, StaffDep, require
from app.services import assistant as assistant_service

router = APIRouter(
    prefix="/assistant", tags=["assistant"], dependencies=[Depends(require("assistant"))]
)


@router.get("/conversations")
async def list_conversations(
    principal: StaffDep, db: SessionDep, job_id: uuid.UUID | None = None
) -> list[ConversationOut]:
    """Sidebar list, newest first (added for the frontend)."""
    rows = await assistant_service.list_conversations(db, principal, job_id)
    return [ConversationOut.model_validate(c) for c in rows]


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationIn, principal: StaffDep, db: SessionDep
) -> ConversationOut:
    return ConversationOut.model_validate(
        await assistant_service.create_conversation(db, principal, body.job_id, body.title)
    )


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: uuid.UUID, principal: StaffDep, db: SessionDep
) -> list[MessageOut]:
    conversation = await assistant_service.get_conversation(db, principal, conversation_id)
    return [
        MessageOut.model_validate(m) for m in await assistant_service.messages(db, conversation.id)
    ]


@router.post("/conversations/{conversation_id}/messages")
async def ask(
    conversation_id: uuid.UUID, body: AskIn, principal: StaffDep, db: SessionDep, providers: ProvidersDep,
    settings: SettingsDep,
) -> MessageOut:  # fmt: skip
    reply = await assistant_service.ask(
        db,
        providers,
        settings,
        principal,
        conversation_id,
        body.question,
        locale=body.locale.value if body.locale else None,
    )
    return MessageOut.model_validate(reply)
