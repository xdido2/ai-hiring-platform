"""ASGI app factory: lifespan -> middleware -> routers -> exception handlers.

`create_app(settings, providers)` is what lets a test build an app against
test settings and fake adapters instead of fighting one global instance.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from app.adapters.registry import Providers, build_providers
from app.api import health
from app.api.candidate import public as candidate_public
from app.api.candidate import session as candidate_session
from app.api.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.api.v1.router import router as v1_router
from app.api.ws import interview as ws_interview
from app.config import Settings, get_settings
from app.db.session import make_engine, make_sessionmaker
from app.errors import AppError, ServiceUnavailable, TooManyRequests
from app.graphs.checkpointer import open_checkpointer
from app.graphs.interview.graph import build_interview_graph
from app.observability.logging import configure_logging
from app.services.live import LiveSessions

log = logging.getLogger("app")

_DOCUMENT_UPLOAD = re.compile(r"^/api/v1/jobs/[^/]+/documents$")
_MULTIPART_SLACK = 64 * 1024  # boundaries and form fields around the file


def body_limit_for(settings: Settings):  # type: ignore[no-untyped-def]
    """The app-wide limit is small; only the upload routes get more (NFR-09)."""

    def limit(method: str, path: str) -> int:
        if method == "POST" and path == "/candidate/applications":
            return settings.cv_max_bytes + _MULTIPART_SLACK
        if method == "POST" and _DOCUMENT_UPLOAD.match(path):
            return settings.reference_max_bytes + _MULTIPART_SLACK
        return settings.default_max_body_bytes

    return limit


def create_app(settings: Settings | None = None, providers: Providers | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Engine in the lifespan, never at import time (build-order.md phase 1).
        engine = make_engine(settings)
        redis = Redis.from_url(settings.redis_url, decode_responses=False)
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.redis = redis
        app.state.queue = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        app.state.providers = providers or build_providers(settings, redis)
        await app.state.providers.storage.ensure_buckets(
            settings.bucket_documents, settings.bucket_audio
        )
        async with open_checkpointer(settings) as checkpointer:
            app.state.checkpointer = checkpointer
            app.state.interview_graph = build_interview_graph(checkpointer)
            app.state.live = LiveSessions()
            if app.state.providers.gateway is not None:
                await app.state.providers.gateway.warm()
            log.info("api started", extra={"environment": settings.environment})
            try:
                yield
            finally:
                await app.state.live.close_all()
                await app.state.queue.aclose()
                if providers is None:
                    await app.state.providers.aclose()
                await redis.aclose()
                await engine.dispose()

    app = FastAPI(
        title="AI Hiring Platform",
        version="0.1.0",
        lifespan=lifespan,
        # Never at "/": the candidate-facing host must not show every
        # recruiter endpoint to whoever opens it (build-order.md phase 1).
        docs_url="/docs" if settings.api_docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.api_docs_enabled else None,
    )

    # Order: Starlette runs the last-added middleware first. The request id
    # wraps everything, the body limit sits inside it, CORS innermost.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),  # never "*"
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["authorization", "content-type", "x-request-id"],
    )
    app.add_middleware(BodyLimitMiddleware, limit_for=body_limit_for(settings))
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health.router)
    app.include_router(v1_router, prefix="/api/v1")
    app.include_router(candidate_public.router, prefix="/candidate")
    app.include_router(candidate_session.router, prefix="/candidate")
    app.include_router(ws_interview.router)

    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError) -> JSONResponse:
        headers = {}
        if isinstance(error, (ServiceUnavailable, TooManyRequests)):
            headers["Retry-After"] = str(error.retry_after)
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
            headers=headers,
        )

    return app


def _module_app() -> FastAPI:
    # `uvicorn app.main:app` needs a module-level instance; tests never import it.
    return create_app()


def __getattr__(name: str) -> FastAPI:
    if name == "app":
        return _module_app()
    raise AttributeError(name)
