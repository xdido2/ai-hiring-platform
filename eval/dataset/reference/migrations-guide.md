# Database migrations

## Alembic basics
Alembic generates migration scripts from SQLAlchemy models with autogenerate. Each revision has an upgrade and a downgrade function, and the revision chain is linear unless branches are merged explicitly.

## Enum changes
Autogenerate does not detect a new value added to a PostgreSQL enum type. Such a change must be written by hand with ALTER TYPE ... ADD VALUE, and a value can never be removed from an enum.

## Safe production migrations
A safe migration is backward compatible: add a nullable column first, backfill in batches, then add the constraint. Never rename a column the running code still reads. Test the downgrade on a copy of production data before release.

## Locks and long migrations
CREATE INDEX takes a lock that blocks writes; use CREATE INDEX CONCURRENTLY outside a transaction for large tables. Long-running ALTER TABLE statements should set lock_timeout so they fail fast instead of queueing every query behind them.
