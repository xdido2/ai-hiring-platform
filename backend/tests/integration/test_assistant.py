"""The assistant through its API, on the fake LLM (FR-G-05, FR-G-07).

The cases that used to come back as "no source": a greeting, a candidate
named in another script and case, a follow-up that names nobody.
"""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

from app.adapters.llm.fake import FakeLLM
from app.adapters.registry import Providers
from app.services.assistant import NO_SOURCE
from tests.fixtures.documents import RESUME_TEXT, make_pdf
from tests.helpers import login, open_job, seed_staff


async def _apply(client: AsyncClient, job_id: str, email: str, name: str) -> None:
    applied = await client.post(
        "/candidate/applications",
        data={"job_id": job_id, "email": email, "full_name": name},
        files={"cv": ("cv.pdf", make_pdf([*RESUME_TEXT.split("\n"), name]))},
    )
    assert applied.status_code == 202, applied.text


async def _ask(
    client: AsyncClient, headers: dict[str, str], conversation: str, question: str, **body: Any
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/assistant/conversations/{conversation}/messages",
        json={"question": question, **body},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    reply: dict[str, Any] = response.json()
    return reply


async def test_greeting_name_and_follow_up_are_answered(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    me = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, me)
    await _apply(app_client, job["id"], "abdurashid@example.com", "Abdurashid Demo")
    await _apply(app_client, job["id"], "ali@example.com", "Ali Valiyev")
    conversation = (
        await app_client.post("/api/v1/assistant/conversations", json={}, headers=me)
    ).json()["id"]

    hello = await _ask(app_client, me, conversation, "привет", locale="uz")
    assert hello["grounding"] == "conversational" and hello["citations"] == []
    assert hello["content"].startswith("Здравствуйте")  # the question's language, not the locale

    about = await _ask(app_client, me, conversation, "Что на счет Абдурашида думаешь?")
    assert about["grounding"] == "cited"
    record = next(c for c in about["citations"] if c["kind"] == "candidate_record")
    assert record["candidate"] == "Abdurashid Demo" and record["application_id"]
    assert "Ali Valiyev" not in about["content"]

    follow_up = await _ask(app_client, me, conversation, "а какие у него оценки?")
    assert [c["candidate"] for c in follow_up["citations"] if c["kind"] == "candidate_record"] == [
        "Abdurashid Demo"
    ]

    overview = await _ask(app_client, me, conversation, "Kubernetes klasterlari?")
    assert overview["grounding"] == "no_source"
    assert overview["content"] == NO_SOURCE["uz"]

    listed = (
        await app_client.get(f"/api/v1/assistant/conversations/{conversation}/messages", headers=me)
    ).json()
    assert [m["role"] for m in listed] == ["user", "assistant"] * 4  # same-transaction tie broken


async def test_another_recruiter_cannot_pull_a_candidate_by_name(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    # FR-G-07: the name lookup runs inside the asker's scope only.
    owner = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, owner)
    await _apply(app_client, job["id"], "abdurashid@example.com", "Abdurashid Demo")
    stranger = await login(app_client, await seed_staff(sessionmaker))
    conversation = (
        await app_client.post("/api/v1/assistant/conversations", json={}, headers=stranger)
    ).json()["id"]
    reply = await _ask(app_client, stranger, conversation, "Абдурашид", locale="ru")
    assert reply["grounding"] == "no_source" and reply["citations"] == []
    assert reply["content"] == NO_SOURCE["ru"]


async def test_chat_that_names_a_candidate_is_not_accepted(
    app_client: AsyncClient,
    providers: Providers,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    # An uncited claim dressed up as small talk is replaced by "no source".
    me = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, me)
    await _apply(app_client, job["id"], "abdurashid@example.com", "Abdurashid Demo")
    providers.llm = FakeLLM(
        overrides={
            "assistant_answer": lambda data: {
                "mode": "chat",
                "answer": "Hi! Abdurashid is clearly the strongest.",
                "citations": [],
            }
        }
    )
    conversation = (
        await app_client.post("/api/v1/assistant/conversations", json={}, headers=me)
    ).json()["id"]
    reply = await _ask(app_client, me, conversation, "hello")
    assert reply["grounding"] == "no_source" and reply["content"] == NO_SOURCE["en"]


async def test_invented_citations_are_dropped(
    app_client: AsyncClient,
    providers: Providers,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    me = await login(app_client, await seed_staff(sessionmaker))
    await open_job(app_client, me)
    providers.llm = FakeLLM(
        overrides={
            "assistant_answer": lambda data: {
                "mode": "answer",
                "answer": "Everyone knows Kubernetes.",
                "citations": ["turn:00000000-0000-0000-0000-000000000000"],
            }
        }
    )
    conversation = (
        await app_client.post("/api/v1/assistant/conversations", json={}, headers=me)
    ).json()["id"]
    reply = await _ask(app_client, me, conversation, "Who knows Kubernetes?")
    assert reply["grounding"] == "no_source" and reply["citations"] == []


async def test_our_candidate_without_a_name_gets_the_candidate_record(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    """Seen live: "ну че как там наш кандидат?" with one candidate got only the
    pipeline overview and "no details in the sources"."""
    me = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, me)
    await _apply(app_client, job["id"], "abdurashid@example.com", "Abdurashid Demo")
    conversation = (
        await app_client.post("/api/v1/assistant/conversations", json={}, headers=me)
    ).json()["id"]

    reply = await _ask(app_client, me, conversation, "ну че как там наш кандидат?")
    assert reply["grounding"] == "cited"
    assert [c["candidate"] for c in reply["citations"] if c["kind"] == "candidate_record"] == [
        "Abdurashid Demo"
    ]
