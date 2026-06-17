"""
PostgreSQL connection pool helper.
Python equivalent of src/lib/db.ts (uses asyncpg instead of node-postgres).
"""
import os
import time
import logging
from typing import Any, Optional

import asyncpg

logger = logging.getLogger("database")

_pool: Optional[asyncpg.Pool] = None


async def get_db_pool() -> asyncpg.Pool:
    """Lazily create (and cache) the asyncpg connection pool."""
    global _pool
    if _pool is not None:
        return _pool

    connection_string = os.environ.get("DATABASE_URL")

    if connection_string:
        ssl_mode = "require" if "railway.net" in connection_string else None
        _pool = await asyncpg.create_pool(dsn=connection_string, ssl=ssl_mode)
    elif os.environ.get("PGHOST"):
        host = os.environ["PGHOST"]
        ssl_mode = "require" if "railway" in host else None
        _pool = await asyncpg.create_pool(
            host=host,
            port=int(os.environ.get("PGPORT", "5432")),
            user=os.environ.get("PGUSER"),
            password=os.environ.get("PGPASSWORD"),
            database=os.environ.get("PGDATABASE"),
            ssl=ssl_mode,
        )
    else:
        raise RuntimeError("DATABASE_URL or PostgreSQL connection variables are not defined")

    return _pool


class QueryResult:
    """Mimics the shape of node-postgres' QueryResult (.rows, .rowCount/.row_count)."""

    def __init__(self, rows: list[asyncpg.Record]):
        self.rows = [dict(r) for r in rows]
        self.rowCount = len(self.rows)  # noqa: N815 - kept for parity with TS naming
        self.row_count = len(self.rows)


async def query(text: str, params: Optional[list[Any]] = None) -> QueryResult:
    """
    Execute a query using the database pool.
    Use this for simple, one-off queries.

    NOTE: asyncpg uses positional placeholders ($1, $2, ...) which is also
    PostgreSQL's native style, so existing $-style SQL from server.ts works
    unchanged.
    """
    start = time.monotonic()
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(text, *(params or []))
    duration_ms = (time.monotonic() - start) * 1000
    result = QueryResult(rows)
    logger.info("Executed query %s (%.1fms, rows=%d)", text, duration_ms, result.rowCount)
    return result


async def get_connection():
    """
    Get a connection from the pool for transactions.
    IMPORTANT: Use as an async context manager, e.g.:

        async with get_connection() as conn:
            async with conn.transaction():
                await conn.execute(...)
    """
    pool = await get_db_pool()
    return pool.acquire()


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
