"""API-level guarantees: health, auth, RBAC boundaries, schema shapes, upload limits."""

from __future__ import annotations

import uuid

from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient

from app.api.candidate.public import PUBLIC_PATHS
from app.api.candidate.schemas import (
    ApplicationReceiptOut,
    CandidateStatusOut,
    InvitePreflightOut,
    JobPublicOut,
    SessionStartOut,
)
from app.deps import get_candidate, get_staff
from app.domain.enums import UserRole
from app.main import create_app
from app.security.invites import new_invite_token
from app.security.tokens import issue_session_token
from tests.conftest import make_providers, make_settings
from tests.fixtures.documents import RESUME_TEXT, make_pdf
from tests.helpers import login, open_job, seed_staff


async def test_health_live_and_ready(app_client: AsyncClient) -> None:
    assert (await app_client.get("/health/live")).json() == {"status": "ok"}
    ready = (await app_client.get("/health/ready")).json()
    assert ready["status"] == "ok"
    assert set(ready["checks"]) == {"postgres", "redis", "storage", "gateway"}


async def test_readiness_red_when_postgres_is_down_liveness_green(clean: None) -> None:
    # FR-H-02: a dead database turns readiness red, never liveness.
    settings = make_settings(database_url="postgresql+psycopg://hiring:hiring@localhost:1/nowhere")
    app = create_app(settings, make_providers())
    # The lifespan needs the database for the checkpointer, so probe the
    # endpoints with a hand-built state instead.
    from redis.asyncio import Redis

    from app.db.session import make_engine

    app.state.engine = make_engine(settings)
    app.state.redis = Redis.from_url(settings.redis_url)
    app.state.providers = make_providers()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health/live")).status_code == 200
        ready = await client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json()["checks"]["postgres"]["ok"] is False
        assert ready.json()["checks"]["redis"]["ok"] is True
    await app.state.redis.aclose()
    await app.state.engine.dispose()


async def test_docs_are_not_at_the_root(app_client: AsyncClient) -> None:
    assert (await app_client.get("/")).status_code == 404


async def test_login_and_generic_failure(app_client: AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    email = await seed_staff(sessionmaker)
    headers = await login(app_client, email)
    me = (await app_client.get("/api/v1/auth/me", headers=headers)).json()
    assert me["role"] == "recruiter"
    wrong = await app_client.post(
        "/api/v1/auth/login", json={"email": email, "password": "nope-nope"}
    )
    unknown = await app_client.post(
        "/api/v1/auth/login", json={"email": "ghost@example.com", "password": "nope-nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # SEC-23: no account enumeration


async def test_candidate_credential_is_403_on_recruiter_routes(
    app_client: AsyncClient, settings
) -> None:  # type: ignore[no-untyped-def]
    # FR-A-01
    token = issue_session_token(settings, uuid.uuid4(), ttl_sec=60)
    for path in (
        "/api/v1/jobs",
        "/api/v1/auth/me",
        f"/api/v1/applications/{uuid.uuid4()}/scorecard",
    ):
        response = await app_client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403, path


async def test_staff_credential_cannot_act_as_candidate(
    app_client: AsyncClient, sessionmaker
) -> None:  # type: ignore[no-untyped-def]
    headers = await login(app_client, await seed_staff(sessionmaker))
    assert (await app_client.get("/candidate/me/status", headers=headers)).status_code == 403


def _dependency_calls(dependant) -> set:  # type: ignore[no-untyped-def]
    calls = {dependant.call}
    for sub in dependant.dependencies:
        calls |= _dependency_calls(sub)
    return calls


def test_every_route_carries_its_guard() -> None:
    # FR-A-03: a new candidate endpoint cannot forget the guard, because the
    # guard is on the router; this test is what notices if someone moves it.
    app = create_app(make_settings(), make_providers())
    checked = 0
    for context in iter_route_contexts(app.routes):
        path = context.path or ""
        dependant = getattr(context, "dependant", None)
        if dependant is None:
            continue
        calls = _dependency_calls(dependant)
        if path.startswith("/candidate"):
            if path in PUBLIC_PATHS:
                assert get_candidate not in calls, path
            else:
                assert get_candidate in calls, path
                checked += 1
        elif path.startswith("/api/v1") and path != "/api/v1/auth/login":
            assert get_staff in calls, path
            checked += 1
    assert checked > 25


def test_candidate_schemas_cannot_carry_internal_fields() -> None:
    # FR-A-06: the exact field set of every candidate response.
    assert set(JobPublicOut.model_fields) == {
        "id",
        "title",
        "description",
        "interview_language",
        "interview_mode",
        "max_duration_min",
    }
    assert set(ApplicationReceiptOut.model_fields) == {"application_id", "job_title", "status"}
    assert set(InvitePreflightOut.model_fields) == {
        "job_title", "interview_language", "interview_mode", "max_duration_min",
        "consent_text", "consent_texts", "consent_version", "processor", "in_progress",
    }  # fmt: skip
    assert set(SessionStartOut.model_fields) == {
        "session_id",
        "session_token",
        "expires_in",
        "ws_url",
        "resumed",
        "mode",
    }
    assert set(CandidateStatusOut.model_fields) == {"session_id", "status", "mode", "ended"}
    forbidden = {
        "rubric",
        "score",
        "verdict",
        "criteria",
        "notes",
        "recommendation",
        "stage",
        "cv_match_score",
    }
    for schema in (
        JobPublicOut,
        ApplicationReceiptOut,
        InvitePreflightOut,
        SessionStartOut,
        CandidateStatusOut,
    ):
        assert not forbidden & set(schema.model_fields), schema.__name__


async def test_hiring_manager_reads_but_cannot_edit(app_client: AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    # FR-A-05
    recruiter = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, recruiter)
    manager = await login(app_client, await seed_staff(sessionmaker, UserRole.hiring_manager))
    assert (await app_client.get(f"/api/v1/jobs/{job['id']}", headers=manager)).status_code == 200
    edit = await app_client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "x"}, headers=manager)
    assert edit.status_code == 403


async def test_other_recruiters_job_is_404(app_client: AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    owner = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, owner)
    stranger = await login(app_client, await seed_staff(sessionmaker))
    assert (await app_client.get(f"/api/v1/jobs/{job['id']}", headers=stranger)).status_code == 404


async def test_illegal_job_transition_is_409(app_client: AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    headers = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, headers)
    await app_client.post(
        f"/api/v1/jobs/{job['id']}/transitions", json={"status": "closed"}, headers=headers
    )
    reopen = await app_client.post(
        f"/api/v1/jobs/{job['id']}/transitions", json={"status": "open"}, headers=headers
    )
    assert reopen.status_code == 409


async def test_upload_limits_and_types(app_client: AsyncClient, sessionmaker, settings) -> None:  # type: ignore[no-untyped-def]
    headers = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, headers)
    url = f"/api/v1/jobs/{job['id']}/documents"
    png = await app_client.post(
        url, files={"file": ("x.pdf", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)}, headers=headers
    )
    assert png.status_code == 415  # the extension lies; the bytes decide
    too_big = b"a" * (settings.reference_max_bytes + 200_000)
    big = await app_client.post(url, files={"file": ("big.txt", too_big)}, headers=headers)
    assert big.status_code == 413  # NFR-09: counted on bytes received
    first = await app_client.post(
        url, files={"file": ("g.pdf", make_pdf(["Alembic guide"]))}, headers=headers
    )
    again = await app_client.post(
        url, files={"file": ("g.pdf", make_pdf(["Alembic guide"]))}, headers=headers
    )
    assert (
        first.status_code == 202 and again.status_code == 200 and again.json()["duplicate"] is True
    )


async def test_public_apply_and_invite_errors(app_client: AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    headers = await login(app_client, await seed_staff(sessionmaker))
    job = await open_job(app_client, headers)
    form = {"job_id": job["id"], "email": "aziz@example.com", "full_name": "Aziz Karimov"}
    cv = {"cv": ("cv.pdf", make_pdf(RESUME_TEXT.split("\n")))}
    applied = await app_client.post("/candidate/applications", data=form, files=cv)
    assert applied.status_code == 202, applied.text
    assert set(applied.json()) == {"application_id", "job_title", "status"}
    again = await app_client.post("/candidate/applications", data=form, files=cv)
    assert (
        again.status_code == 202
        and again.json()["application_id"] == applied.json()["application_id"]
    )
    unknown = await app_client.post(
        "/candidate/invites/resolve", json={"token": new_invite_token()}
    )
    assert unknown.status_code == 404
