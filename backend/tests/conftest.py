"""Test fixtures shared by every layer.

- `settings`: explicit test settings against a separate `hiring_test`
  database and Redis db 15, every AI provider faked (FR-H-04: no keys).
- Migrations run once per session with Alembic itself, so the schema under
  test is the migrated schema, not `metadata.create_all()`.
- `db`: a session inside a transaction that is rolled back after the test
  (build-order.md: tests that commit to a shared database pass alone and
  fail in a suite). Service commits become savepoints.
- `clean`: TRUNCATE after the test, for tests that need real commits from
  several connections (concurrency, the app, LangGraph's own pool).
"""

from __future__ import annotations

import faulthandler
import os
import signal
from collections.abc import AsyncIterator, Iterator
from typing import Any

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.adapters.embeddings.fake import FakeEmbeddings
from app.adapters.llm.fake import FakeLLM
from app.adapters.registry import Providers
from app.adapters.reranker.fake import FakeReranker
from app.adapters.storage.local import LocalStorage
from app.adapters.stt.fake import FakeSTT
from app.adapters.tts.fake import FakeTTS
from app.adapters.vad.energy import EnergyFactory
from app.config import Settings
from app.db.session import make_engine

# `kill -USR1 <pid>` dumps every thread's stack: the way to see a hang.
faulthandler.register(signal.SIGUSR1, all_threads=True)

PG_HOST = os.environ.get("TEST_PG", "localhost:55432")
TEST_DB_URL = f"postgresql+psycopg://hiring:hiring@{PG_HOST}/hiring_test"
TEST_REDIS_URL = os.environ.get("TEST_REDIS", "redis://localhost:56379/15")

APP_TABLES = (
    "assistant_messages, assistant_conversations, audit_log, review_decisions, criterion_overrides, "
    "evidence, run_highlights, criterion_scores, grading_runs, interview_turns, interview_sessions, "
    "interview_invites, applications, document_chunks, documents, rubric_criteria, rubrics, jobs, users"
)


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": TEST_DB_URL,
        "redis_url": TEST_REDIS_URL,
        "jwt_secret": "test-secret-0123456789abcdef0123456789",
        "environment": "ci",
        "log_level": "WARNING",
        "storage_backend": "local",
        "local_storage_dir": "",
        "llm_provider": "fake",
        "stt_provider": "fake",
        "tts_provider": "fake",
        "embeddings_provider": "fake",
        "reranker_provider": "fake",
        "vad_provider": "energy",
        # The synthetic voice tests are timed against a 600 ms end-of-turn window.
        "end_of_turn_ms": 600,
        "rerank_cutoff": 0.1,
        "gateway_wait_timeout_sec": 2.0,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def make_providers() -> Providers:
    return Providers(
        llm=FakeLLM(),
        stt=FakeSTT(),
        tts=FakeTTS(),
        embeddings=FakeEmbeddings(),
        reranker=FakeReranker(),
        storage=LocalStorage(None),
        vad_factory=EnergyFactory(),
    )


def _ensure_database() -> None:
    admin = (
        TEST_DB_URL.replace("postgresql+psycopg://", "postgresql://").rsplit("/", 1)[0] + "/hiring"
    )
    with psycopg.connect(admin, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = 'hiring_test'").fetchone()
        if not exists:
            conn.execute("CREATE DATABASE hiring_test")


def _migrate() -> None:
    from alembic import command
    from alembic.config import Config

    from app.config import get_settings

    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ.setdefault("JWT_SECRET", "test-secret-0123456789abcdef0123456789")
    for key in (
        "LLM_PROVIDER",
        "STT_PROVIDER",
        "TTS_PROVIDER",
        "EMBEDDINGS_PROVIDER",
        "RERANKER_PROVIDER",
    ):
        os.environ[key] = "fake"
    get_settings.cache_clear()
    config = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    command.upgrade(config, "head")
    get_settings.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    _ensure_database()
    _migrate()
    yield


@pytest.fixture(scope="session")
def settings() -> Settings:
    return make_settings()


@pytest.fixture(scope="session")
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = make_engine(settings)
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
def sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


async def truncate_all(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {APP_TABLES} CASCADE"))
        await connection.execute(
            text(
                "DO $$ BEGIN IF to_regclass('checkpoints') IS NOT NULL THEN "
                "TRUNCATE checkpoints, checkpoint_blobs, checkpoint_writes; END IF; END $$"
            )
        )


@pytest.fixture
async def clean(engine: AsyncEngine, redis: Redis) -> AsyncIterator[None]:
    await truncate_all(engine)
    yield
    await truncate_all(engine)


@pytest.fixture
async def redis(settings: Settings) -> AsyncIterator[Redis]:
    client = Redis.from_url(settings.redis_url)
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture
def providers() -> Providers:
    return make_providers()


@pytest.fixture
async def app_client(
    settings: Settings, providers: Providers, clean: None
) -> AsyncIterator[AsyncClient]:
    from app.main import create_app

    app = create_app(settings, providers)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            client.app = app  # type: ignore[attr-defined]
            yield client
