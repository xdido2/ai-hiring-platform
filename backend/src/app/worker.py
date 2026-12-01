"""ARQ worker: ingestion, grading, recording finalize, and the session reaper.

Delivery is at-least-once (NFR-08), so every job is idempotent by key:
- ingest_document     by document status + (document_id, chunk_index)
- grade_session       by grading_runs.idempotency_key
- resume_grading      by the run's status (only awaiting_review resumes)
- finalize_recording  by recording_status (ready is a no-op; the object is overwritten, never appended)

The worker holds no model (ADR-0013): embeddings and reranking are gateway
calls at worker priority, and while any interview is live it may hold at most
one `llm` slot (NFR-05, enforced by the limiter).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from arq import Retry, cron
from arq.connections import RedisSettings
from redis.asyncio import Redis

from app.adapters.gateway.client import GatewayRateLimited, GatewayUnavailable
from app.adapters.gateway.limiter import SlotTimeout
from app.adapters.registry import Providers, build_providers
from app.config import ConfigurationError, Settings, get_settings
from app.db.session import make_engine, make_sessionmaker
from app.graphs.checkpointer import open_checkpointer
from app.graphs.grading.graph import build_grading_graph
from app.observability.logging import configure_logging
from app.services import grading, ingestion, interview_session, recording

log = logging.getLogger("app.worker")
TRANSIENT = (GatewayUnavailable, GatewayRateLimited, SlotTimeout, ConnectionError)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    await init_context(ctx, settings)


async def init_context(
    ctx: dict[str, Any], settings: Settings, providers: Providers | None = None
) -> None:
    """Everything a job needs, built once per worker process. Tests call this
    with fake providers to run the real job functions (tests/e2e)."""
    engine = make_engine(settings)
    redis = Redis.from_url(settings.redis_url)
    ctx["settings"] = settings
    ctx["engine"] = engine
    ctx["sessionmaker"] = make_sessionmaker(engine)
    ctx["redis_client"] = redis
    ctx["providers"] = providers or build_providers(settings, redis, with_vad=False)
    ctx["owns_providers"] = providers is None
    await ctx["providers"].storage.ensure_buckets(settings.bucket_documents, settings.bucket_audio)
    ctx["checkpointer_cm"] = open_checkpointer(settings)
    checkpointer = await ctx["checkpointer_cm"].__aenter__()
    ctx["grading_graph"] = build_grading_graph(checkpointer)
    log.info("worker started")


async def shutdown(ctx: dict[str, Any]) -> None:
    # Tolerates a startup that failed half-way, so the real error stays the one reported.
    if "checkpointer_cm" in ctx:
        await ctx["checkpointer_cm"].__aexit__(None, None, None)
    if ctx.get("owns_providers") and "providers" in ctx:
        await ctx["providers"].aclose()
    if "redis_client" in ctx:
        await ctx["redis_client"].aclose()
    if "engine" in ctx:
        await ctx["engine"].dispose()


async def ingest_document(ctx: dict[str, Any], document_id: str) -> str:
    try:
        status = await ingestion.ingest_document(
            ctx["sessionmaker"], ctx["providers"], ctx["settings"], uuid.UUID(document_id)
        )
    except TRANSIENT as error:
        # The document stays `indexing`; a CV uploaded while the gateway is
        # down is retried, not lost (ADR-0013).
        raise Retry(defer=min(300, 10 * ctx.get("job_try", 1))) from error
    return status.value


async def grade_session(ctx: dict[str, Any], session_id: str) -> str | None:
    run = await grading.run_grading(
        ctx["sessionmaker"],
        ctx["providers"],
        ctx["settings"],
        ctx["grading_graph"],
        uuid.UUID(session_id),
    )
    return None if run is None else run.status.value


async def resume_grading(ctx: dict[str, Any], run_id: str, decision_id: str) -> str | None:
    run = await grading.resume_after_review(
        ctx["sessionmaker"], ctx["providers"], ctx["settings"], ctx["grading_graph"],
        uuid.UUID(run_id), uuid.UUID(decision_id),
    )  # fmt: skip
    return None if run is None else run.status.value


async def finalize_recording(ctx: dict[str, Any], session_id: str) -> str:
    status = await recording.finalize_recording(
        ctx["sessionmaker"], ctx["providers"].storage, ctx["settings"], uuid.UUID(session_id)
    )
    return status.value


async def reap_sessions(ctx: dict[str, Any]) -> dict[str, int]:
    return await interview_session.reap(
        ctx["sessionmaker"], ctx["redis_client"], ctx["redis"], ctx["settings"]
    )


def _redis_settings() -> RedisSettings | None:
    # ARQ reads this at import. Settings stay the only reader of the
    # environment; an unconfigured import (a test collecting this module) gets None.
    try:
        return RedisSettings.from_dsn(get_settings().redis_url)
    except ConfigurationError:
        return None


class WorkerSettings:
    functions = [ingest_document, grade_session, resume_grading, finalize_recording]  # noqa: RUF012
    cron_jobs = [cron(reap_sessions, second={0, 15, 30, 45}, run_at_startup=True, unique=True)]  # noqa: RUF012
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _redis_settings()
    max_jobs = 4
    max_tries = 6
    job_timeout = 900
    keep_result = 3600
    allow_abort_jobs = True
