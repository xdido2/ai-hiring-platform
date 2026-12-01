"""E2E fixtures: the real app in a TestClient (WebSockets need it), fake AI
providers, the real ARQ worker run in burst mode inside the app's loop."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import psycopg
import pytest
import redis as sync_redis
from starlette.testclient import TestClient

from app.adapters.registry import Providers
from app.config import Settings
from app.domain.enums import UserRole
from app.main import create_app
from tests.conftest import APP_TABLES, TEST_DB_URL, make_providers
from tests.factories import make_user
from tests.fixtures.documents import REFERENCE_GUIDE, RESUME_TEXT, make_pdf
from tests.helpers import PASSWORD, RUBRIC, drain_queue


def _truncate() -> None:
    with psycopg.connect(
        TEST_DB_URL.replace("postgresql+psycopg://", "postgresql://"), autocommit=True
    ) as conn:
        conn.execute(f"TRUNCATE {APP_TABLES} CASCADE")
        conn.execute(
            "DO $$ BEGIN IF to_regclass('checkpoints') IS NOT NULL THEN "
            "TRUNCATE checkpoints, checkpoint_blobs, checkpoint_writes; END IF; END $$"
        )


@dataclass
class Stack:
    client: TestClient
    providers: Providers
    settings: Settings
    sockets: list[Any] = field(default_factory=list)

    def connect(self, session_token: str) -> Any:
        """Open the interview socket and authenticate. Closed by the fixture
        even when the test fails, or the app's loop never stops."""
        cm = self.client.websocket_connect("/ws/interview")
        socket = cm.__enter__()
        self.sockets.append(cm)
        socket.send_json({"type": "auth", "token": session_token})
        return socket

    def disconnect(self, socket: Any) -> None:
        """Close like a browser tab: exit the socket's context (a bare close()
        leaves the test session's task running and the app loop never stops)."""
        if socket in self.sockets:
            self.sockets.remove(socket)
        with contextlib.suppress(Exception):
            socket.__exit__(None, None, None)

    @property
    def app(self) -> Any:
        return self.client.app

    def drain(self) -> None:
        self.client.portal.call(drain_queue, self.settings, self.providers)  # type: ignore[union-attr]

    def seed_staff(self, role: UserRole = UserRole.recruiter) -> dict[str, str]:
        async def seed() -> str:
            async with self.app.state.sessionmaker() as db:
                user = await make_user(db, role=role, password=PASSWORD)
                await db.commit()
                return user.email

        email = self.client.portal.call(seed)  # type: ignore[union-attr]
        token = self.client.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        ).json()
        return {"Authorization": f"Bearer {token['access_token']}"}

    def open_job(self, headers: dict[str, str], **job: Any) -> dict[str, Any]:
        body = {
            "title": "Backend Python Engineer",
            "description": "Async APIs with FastAPI and PostgreSQL.",
            "interview_language": "en",
            "interview_mode": "text",
            "max_turns": 8,
            "max_duration_sec": 900,
            **job,
        }
        created = self.client.post("/api/v1/jobs", json=body, headers=headers).json()
        rubric = self.client.post(
            f"/api/v1/jobs/{created['id']}/rubrics", json=RUBRIC, headers=headers
        ).json()
        assert (
            self.client.post(
                f"/api/v1/rubrics/{rubric['id']}/activate", headers=headers
            ).status_code
            == 200
        )
        opened = self.client.post(
            f"/api/v1/jobs/{created['id']}/transitions", json={"status": "open"}, headers=headers
        )
        assert opened.status_code == 200, opened.text
        self.client.post(
            f"/api/v1/jobs/{created['id']}/documents",
            files={"file": ("guide.txt", REFERENCE_GUIDE.encode())},
            data={"kind": "reference", "trust_level": "trusted"},
            headers=headers,
        )
        return opened.json()

    def apply_and_invite(
        self, headers: dict[str, str], job_id: str, email: str = "aziz@example.com"
    ) -> tuple[str, str]:
        applied = self.client.post(
            "/candidate/applications",
            data={"job_id": job_id, "email": email, "full_name": "Aziz Karimov"},
            files={"cv": ("cv.pdf", make_pdf(RESUME_TEXT.split("\n")))},
        )
        assert applied.status_code == 202, applied.text
        self.drain()  # ingest the reference doc and the CV, analyze the CV
        application_id = applied.json()["application_id"]
        invite = self.client.post(f"/api/v1/applications/{application_id}/invites", headers=headers)
        assert invite.status_code == 201, invite.text
        return application_id, invite.json()["token"]

    def start(
        self, invite_token: str, mode: str = "text", language: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"token": invite_token, "consent": True, "mode": mode}
        if language is not None:
            body["language"] = language
        started = self.client.post("/candidate/sessions", json=body)
        assert started.status_code in (200, 201), started.text
        return started.json()


@contextlib.contextmanager
def open_stack(settings: Settings) -> Iterator[Stack]:
    """A clean database and Redis, fake providers, the app in a TestClient.
    Tests that need other settings than the session's call this directly."""
    _truncate()
    sync_redis.Redis.from_url(settings.redis_url).flushdb()
    providers = make_providers()
    app = create_app(settings, providers)
    with TestClient(app) as client:
        stack = Stack(client=client, providers=providers, settings=settings)
        try:
            yield stack
        finally:
            for cm in stack.sockets:
                with contextlib.suppress(Exception):
                    cm.__exit__(None, None, None)
    _truncate()


@pytest.fixture
def stack(settings: Settings) -> Iterator[Stack]:
    with open_stack(settings) as opened:
        yield opened
