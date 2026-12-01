"""Postgres-backed LangGraph checkpointer: the conversation outlives the process.

FR-D-07: an active session survives an API or worker restart because its
state lives here, addressed by `thread_id`, and nowhere else.

Its own psycopg pool, not SQLAlchemy's (stack.md §3): the saver needs
connections opened with autocommit=True and row_factory=dict_row, which
SQLAlchemy's pool does not hand out. Both pools are sized in settings so
together they stay under Postgres max_connections.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import Settings


@asynccontextmanager
async def open_checkpointer(settings: Settings) -> AsyncIterator[AsyncPostgresSaver]:
    pool: AsyncConnectionPool = AsyncConnectionPool(
        conninfo=settings.psycopg_conninfo,
        min_size=1,
        max_size=settings.checkpoint_pool_size,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
        open=False,
    )
    await pool.open()
    try:
        saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
        await saver.setup()  # creates/migrates LangGraph's own tables, idempotent
        yield saver
    finally:
        await pool.close()
