"""Alembic environment, wired to the application's settings and models.

- URL from app.config (never from alembic.ini);
- `import app.db.models` so Base.metadata is populated;
- async engine (psycopg in async mode) with `run_sync`;
- compare_type / compare_server_default, so autogenerate on unchanged models
  is empty: that emptiness is the proof this file is wired correctly.
"""

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.db.models  # noqa: F401  registers every table
from app.config import get_settings
from app.db.base import Base

config = context.config
target_metadata = Base.metadata

# LangGraph's checkpoint tables live in the same database but are owned by
# langgraph-checkpoint-postgres (it migrates them itself). Autogenerate must
# not propose dropping them.
_FOREIGN_TABLES = {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}


def include_object(obj, name, type_, reflected, compare_to):  # type: ignore[no-untyped-def]
    if type_ == "table" and name in _FOREIGN_TABLES:
        return False
    return True


def _configure(connection: Connection | None = None, url: str | None = None) -> None:
    context.configure(
        connection=connection,
        url=url,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        include_object=include_object,
        literal_binds=connection is None,
    )


def run_migrations_offline() -> None:
    _configure(url=get_settings().database_url_plain)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_settings().database_url_plain
    engine = async_engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
