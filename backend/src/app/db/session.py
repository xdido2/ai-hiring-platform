"""Engine and session factory.

Created in the app lifespan / worker startup, never at import time: a
module-level engine connects during test collection and during `alembic` runs.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url_plain,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=5,
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: with it on, every attribute read after commit()
    # fires a new query, i.e. a lazy load after the transaction closed, which
    # async SQLAlchemy refuses outright.
    return async_sessionmaker(engine, expire_on_commit=False)
