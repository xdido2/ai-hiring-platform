"""Endpoints added for the frontend: pipeline stage totals and the assistant sidebar."""

from __future__ import annotations

from httpx import AsyncClient

from tests.fixtures.documents import RESUME_TEXT, make_pdf
from tests.helpers import login, open_job, seed_staff


async def test_stage_counts_group_by_stage_and_hide_other_recruiters_jobs(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    owner = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, owner)
    empty = await app_client.get(f"/api/v1/jobs/{job['id']}/stage-counts", headers=owner)
    assert empty.status_code == 200 and empty.json() == {}

    for i in range(3):
        applied = await app_client.post(
            "/candidate/applications",
            data={"job_id": job["id"], "email": f"c{i}@example.com", "full_name": f"Candidate {i}"},
            files={"cv": (f"cv{i}.pdf", make_pdf([*RESUME_TEXT.split("\n"), f"ref {i}"]))},
        )
        assert applied.status_code == 202, applied.text
    counts = await app_client.get(f"/api/v1/jobs/{job['id']}/stage-counts", headers=owner)
    assert counts.json() == {"applied": 3}

    stranger = await login(app_client, await seed_staff(sessionmaker))
    hidden = await app_client.get(f"/api/v1/jobs/{job['id']}/stage-counts", headers=stranger)
    assert hidden.status_code == 404


async def test_conversations_list_is_per_recruiter_and_newest_first(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
) -> None:
    me = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, me)
    first = await app_client.post(
        "/api/v1/assistant/conversations", json={"title": "first"}, headers=me
    )
    second = await app_client.post(
        "/api/v1/assistant/conversations", json={"title": "second", "job_id": job["id"]}, headers=me
    )
    assert first.status_code == second.status_code == 201

    listed = (await app_client.get("/api/v1/assistant/conversations", headers=me)).json()
    assert [c["title"] for c in listed] == ["second", "first"]
    scoped = (
        await app_client.get(
            "/api/v1/assistant/conversations", params={"job_id": job["id"]}, headers=me
        )
    ).json()
    assert [c["title"] for c in scoped] == ["second"]

    other = await login(app_client, await seed_staff(sessionmaker))
    assert (await app_client.get("/api/v1/assistant/conversations", headers=other)).json() == []


async def test_voice_preview_is_a_cached_wav_of_a_fixed_sentence(
    app_client: AsyncClient,
    sessionmaker,  # type: ignore[no-untyped-def]
    providers,  # type: ignore[no-untyped-def]
) -> None:
    staff = await login(app_client, await seed_staff(sessionmaker))
    first = await app_client.get("/api/v1/voices/sevara/preview?language=ru", headers=staff)
    assert first.status_code == 200
    assert first.headers["content-type"] == "audio/wav"
    assert first.content[:4] == b"RIFF"
    calls = len(providers.tts.calls)
    again = await app_client.get("/api/v1/voices/sevara/preview?language=ru", headers=staff)
    assert again.content == first.content
    assert len(providers.tts.calls) == calls  # served from the cache, no second synthesis
    assert providers.tts.calls[-1].startswith("Здравствуйте")  # fixed text, not caller text

    unknown = await app_client.get("/api/v1/voices/nobody/preview", headers=staff)
    assert unknown.status_code == 404
    assert len(providers.tts.calls) == calls  # an unknown id never reaches the provider
    bad_language = await app_client.get("/api/v1/voices/sevara/preview?language=fr", headers=staff)
    assert bad_language.status_code == 422
    assert (await app_client.get("/api/v1/voices/sevara/preview")).status_code == 401
