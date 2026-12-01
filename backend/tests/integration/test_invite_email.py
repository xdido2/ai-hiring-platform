"""The invitation is emailed to the candidate (the brief's stretch goal).

The relay is replaced by a list: what matters is who gets which link, and
that a failed send never fails the invite.
"""

from __future__ import annotations

import smtplib
from collections.abc import AsyncIterator
from email.message import EmailMessage
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.services import mailer
from tests.conftest import make_providers, make_settings
from tests.fixtures.documents import RESUME_TEXT, make_pdf
from tests.helpers import login, open_job, seed_staff


@pytest.fixture
async def mail_client(clean: None) -> AsyncIterator[AsyncClient]:
    app = create_app(
        make_settings(smtp_host="mail.test", public_app_url="https://hire.example"),
        make_providers(),
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


async def _invite(client: AsyncClient, sessionmaker: Any) -> tuple[dict[str, Any], str]:
    me = await login(client, await seed_staff(sessionmaker))
    job = await open_job(client, me, interview_language="ru")
    applied = await client.post(
        "/candidate/applications",
        data={"job_id": job["id"], "email": "aziz@example.com", "full_name": "Aziz Karimov"},
        files={"cv": ("cv.pdf", make_pdf(RESUME_TEXT.split("\n")))},
    )
    assert applied.status_code == 202, applied.text
    application_id = applied.json()["application_id"]
    issued = await client.post(f"/api/v1/applications/{application_id}/invites", headers=me)
    assert issued.status_code == 201, issued.text
    return issued.json(), job["title"]


async def test_the_link_goes_to_the_candidate(
    mail_client: AsyncClient,
    sessionmaker: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[EmailMessage] = []
    monkeypatch.setattr(mailer, "_deliver", lambda _settings, message: sent.append(message))
    issued, title = await _invite(mail_client, sessionmaker)

    assert issued["emailed_to"] == "aziz@example.com"
    assert len(sent) == 1
    message = sent[0]
    assert message["To"] == "aziz@example.com"
    assert message["Subject"] == f"Приглашение на интервью: {title}"  # the job's language
    body = message.get_content()
    assert f"https://hire.example/interview/{issued['token']}" in body
    assert "Aziz Karimov" in body


async def test_a_failed_send_still_issues_the_invite(
    mail_client: AsyncClient,
    sessionmaker: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_settings: Any, _message: EmailMessage) -> None:
        raise smtplib.SMTPRecipientsRefused({})

    monkeypatch.setattr(mailer, "_deliver", refuse)
    issued, _ = await _invite(mail_client, sessionmaker)
    assert issued["emailed_to"] is None
    assert issued["link"] == f"/interview/{issued['token']}"  # the recruiter passes it on
