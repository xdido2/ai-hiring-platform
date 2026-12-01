"""Pure ASGI middleware: request id + access log, and the byte-counted body limit.

Pure ASGI rather than BaseHTTPMiddleware: the body limit has to sit *inside*
the receive channel, and BaseHTTPMiddleware also breaks streaming and
WebSocket scopes in subtle ways.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from collections.abc import Callable
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability.logging import request_id_var

log = logging.getLogger("app.http")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode()
        request_id = incoming if re.fullmatch(r"[\w-]{8,64}", incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = {"code": 0}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - started
            if scope["type"] == "http":
                route = scope.get("route")
                path_template = getattr(route, "path", "unmatched")
                log.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": path_template,  # the template, never ids or query strings
                        "status": status["code"],
                        "ms": round(elapsed * 1000, 1),
                    },
                )
            request_id_var.reset(token)


class BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Counts bytes actually received and aborts past the route's limit (NFR-09).

    A Content-Length check is not a limit: it trusts a header the client
    wrote. This wraps `receive`, so the multipart parser downstream sees the
    stream end in an exception the moment the limit is crossed, the handler
    never runs, and no object is written to storage.
    """

    def __init__(self, app: ASGIApp, *, limit_for: Callable[[str, str], int]) -> None:
        self.app = app
        self.limit_for = limit_for

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope["method"], scope["path"])
        received = 0
        state = {"exceeded": False, "started": False}

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    state["exceeded"] = True
                    raise BodyTooLarge()
            return message

        async def guarded_send(message: Message) -> None:
            # FastAPI turns any exception raised while it parses a body into a
            # 400. Once the limit has been crossed, whatever the app answers is
            # replaced by the one true answer: 413.
            if state["exceeded"]:
                if message["type"] == "http.response.start" and not state["started"]:
                    state["started"] = True
                    await _send_json(send, 413, _TOO_LARGE)
                return
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except BodyTooLarge:
            if not state["started"]:
                state["started"] = True
                await _send_json(send, 413, _TOO_LARGE)


_TOO_LARGE = {"error": {"code": "payload_too_large", "message": "request body too large"}}


async def _send_json(send: Send, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
