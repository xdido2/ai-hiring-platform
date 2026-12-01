"""Helpers shared by the API and e2e tests."""

from __future__ import annotations

from typing import Any

from arq.connections import RedisSettings
from arq.worker import Worker
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.registry import Providers
from app.config import Settings
from app.domain.enums import UserRole
from tests.factories import make_user

PASSWORD = "correct horse battery staple"

RUBRIC = {
    "pass_threshold": "0.6",
    "criteria": [
        {
            "code": "async_python",
            "title": "Async Python",
            "description": "Explains asyncio event loop and awaiting I/O in FastAPI services.",
            "kind": "required_skill",
            "weight": "0.5",
            "probe_hint": "asyncio event loop FastAPI services",
        },
        {
            "code": "db_migrations",
            "title": "Database migrations",
            "description": "Has run PostgreSQL schema migrations with Alembic and handled rollback.",
            "kind": "must_check_topic",
            "weight": "0.5",
            "probe_hint": "PostgreSQL migrations Alembic rollback",
        },
        {
            "code": "blames_others",
            "title": "Blames others",
            "description": "Blames teammates for failures.",
            "kind": "red_flag",
            "weight": "0.1",
        },
    ],
}


async def seed_staff(
    sessionmaker: async_sessionmaker[AsyncSession], role: UserRole = UserRole.recruiter
) -> str:
    async with sessionmaker() as db:
        user = await make_user(db, role=role, password=PASSWORD)
        await db.commit()
        return user.email


async def login(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def open_job(client: AsyncClient, headers: dict[str, str], **job: Any) -> dict[str, Any]:
    body = {
        "title": "Backend Python Engineer",
        "description": "Async APIs with FastAPI and PostgreSQL.",
        "interview_language": "en",
        "interview_mode": "text",
        "max_turns": 8,
        "max_duration_sec": 900,
        **job,
    }
    created = (await client.post("/api/v1/jobs", json=body, headers=headers)).json()
    rubric = (
        await client.post(f"/api/v1/jobs/{created['id']}/rubrics", json=RUBRIC, headers=headers)
    ).json()
    activated = await client.post(f"/api/v1/rubrics/{rubric['id']}/activate", headers=headers)
    assert activated.status_code == 200, activated.text
    opened = await client.post(
        f"/api/v1/jobs/{created['id']}/transitions", json={"status": "open"}, headers=headers
    )
    assert opened.status_code == 200, opened.text
    return {**opened.json(), "rubric": activated.json()}


async def drain_queue(settings: Settings, providers: Providers) -> None:
    """Run the real ARQ worker in burst mode, with the given (fake) providers,
    until the queue is empty: the jobs under test are the production ones."""
    from app import worker as w

    async def startup(ctx: dict[str, Any]) -> None:
        await w.init_context(ctx, settings, providers)

    worker = Worker(
        functions=w.WorkerSettings.functions,
        redis_settings=RedisSettings.from_dsn(settings.redis_url),
        burst=True,
        poll_delay=0.05,
        on_startup=startup,
        on_shutdown=w.shutdown,
        handle_signals=False,
        max_jobs=1,
        keep_result=0,
    )
    try:
        await worker.main()
    finally:
        await worker.close()
