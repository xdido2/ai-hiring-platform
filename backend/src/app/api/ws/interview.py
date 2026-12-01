"""The interview WebSocket: transport only (code-layout.md rule 3).

Authenticates the first frame, maps frames to `LiveInterview` methods, and
maps service errors to close codes. It owns no conversation state, which is
the whole disconnect/resume story: the socket dying destroys nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.api.ws import protocol as p
from app.domain.audio import resample_pcm16
from app.security.tokens import InvalidToken, decode
from app.services.interview_session import AlreadyOpen, SessionClosed
from app.services.live import LiveDeps, LiveInterview

router = APIRouter()
log = logging.getLogger("app.ws")


class _Transport:
    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.closed = False
        self._lock = asyncio.Lock()  # frames from concurrent tasks must not interleave

    async def send_json(self, data: dict[str, Any]) -> None:
        if self.closed:
            return
        async with self._lock:
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await self.websocket.send_json(data)

    async def send_bytes(self, data: bytes) -> None:
        if self.closed:
            return
        async with self._lock:
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await self.websocket.send_bytes(data)

    async def close(self, code: int, reason: str) -> None:
        if self.closed:
            return
        self.closed = True
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await self.websocket.close(code=code, reason=reason[:120])


@router.websocket("/ws/interview")
async def interview_socket(websocket: WebSocket) -> None:
    state = websocket.app.state
    await websocket.accept()
    transport = _Transport(websocket)
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)
        auth = p.client_message.validate_python(first)
        if not isinstance(auth, p.Auth):
            raise ValueError("first frame must be auth")
        # FR-C-05: only the session credential opens the socket; an invite
        # token or a recruiter JWT fails the audience check.
        claims = decode(state.settings, auth.token, audience="interview-session")
    except (TimeoutError, ValueError, ValidationError, WebSocketDisconnect):
        await transport.close(p.CLOSE_UNAUTHENTICATED, "authenticate first")
        return
    except InvalidToken:
        await transport.close(p.CLOSE_FORBIDDEN, "invalid session credential")
        return

    deps = LiveDeps(
        settings=state.settings,
        sessionmaker=state.sessionmaker,
        redis=state.redis,
        queue=state.queue,
        providers=state.providers,
        graph=state.interview_graph,
    )
    live = LiveInterview(deps, claims.subject, transport)
    try:
        await live.open()
    except SessionClosed as error:
        await transport.close(p.CLOSE_SESSION_CLOSED, error.message)
        return
    except AlreadyOpen as error:
        await transport.close(p.CLOSE_ALREADY_OPEN, error.message)
        return
    state.live.add(live)
    sample_rate = state.settings.sample_rate
    try:
        while not transport.closed:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                audio: bytes = message["bytes"]
                if sample_rate != state.settings.sample_rate:
                    audio = resample_pcm16(audio, sample_rate, state.settings.sample_rate)
                await live.handle_audio(audio)
                continue
            try:
                frame = p.client_message.validate_json(message.get("text") or "")
            except ValidationError:
                await transport.send_json(
                    {"type": "error", "code": "bad_frame", "message": "unrecognized frame"}
                )
                continue
            if isinstance(frame, p.TextAnswer):
                await live.handle_text(frame.text)
            elif isinstance(frame, p.Control):
                await live.handle_control(frame.action)
            elif isinstance(frame, p.Playback):
                await live.handle_playback(frame.utterance_id, frame.event, frame.played_ms)
            elif isinstance(frame, p.Start):
                sample_rate = frame.sample_rate
            elif isinstance(frame, p.Ping):
                await transport.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        state.live.remove(live)
        await live.close()
        await transport.close(1000, "bye")
