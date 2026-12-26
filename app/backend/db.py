# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""PostgreSQL — the one store every module writes to.

Connection: `RST_DB_URL` (falls back to the older `RST_USER_DB_URL`, so an
existing deployment keeps working). Not configured → `enabled()` is False and
each store decides how to degrade (most return "nothing recorded"; the user
table falls back to the single account in the environment).

Pool: a *synchronous* psycopg pool; the async helpers hop to a thread. Not
psycopg's AsyncConnectionPool on purpose — an async pool is bound to the loop
it was opened on, and the gateway runs on more than one loop (each TestClient,
`asyncio.run` in scripts). A thread pool works from any of them.

Migrations: `migrations/<domain>/NNN_<name>.sql`, applied once each, ordered by
their path relative to `migrations/` (so `core/...` before `inventory/...`,
and within a domain by number). Applied paths are recorded in
`rst_schema_migrations`. A file runs inside one transaction; a failing file
stops the run and is retried on the next start. Never edit a file once it has
shipped — add the next number.

API (sync, for code already off the event loop):
    run(sql, params=(), fetch=False) -> list[tuple]
    rows(sql, params=()) -> list[dict]
    connect() -> pooled connection (context manager, autocommit)
    transaction() -> pooled connection inside one transaction
Async (from route handlers / background tasks):
    await arun(...), await arows(...), await arow(...) -> dict | None
JSON values: wrap with `Json(value)` (psycopg's Jsonb).
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from psycopg.types.json import Jsonb as Json  # noqa: F401 — re-exported for stores

logger = logging.getLogger("rst.db")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATIONS_TABLE = "rst_schema_migrations"
# Arbitrary constant: serialises migration runs across workers / replicas.
_MIGRATION_LOCK_ID = 7_310_455_201

# Short on purpose — see user_db: an unreachable database must fail fast, not
# hold a request for however long the OS takes to give up on a TCP connect.
CONNECT_TIMEOUT_S = 5

_pool = None
_pool_url = ""
_pool_lock = threading.Lock()


def url() -> str:
    return (os.environ.get("RST_DB_URL", "").strip()
            or os.environ.get("RST_USER_DB_URL", "").strip())


def enabled() -> bool:
    return bool(url())


def _get_pool():
    """Lazily open the pool; reopen it when the URL changed (settings, tests)."""
    global _pool, _pool_url
    u = url()
    if not u:
        raise RuntimeError("database not configured (RST_DB_URL)")
    with _pool_lock:
        if _pool is not None and _pool_url == u:
            return _pool
        old = _pool
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            u,
            min_size=0,
            max_size=int(os.environ.get("RST_DB_POOL_MAX", "10") or 10),
            timeout=CONNECT_TIMEOUT_S,
            kwargs={"autocommit": True, "connect_timeout": CONNECT_TIMEOUT_S},
            open=True,
        )
        _pool_url = u
    if old is not None:
        old.close()
    return _pool


def close() -> None:
    global _pool, _pool_url
    with _pool_lock:
        old, _pool, _pool_url = _pool, None, ""
    if old is not None:
        old.close()


# An open pool left for the GC at interpreter shutdown joins its worker threads
# in __del__, which Python 3.14 refuses (PythonFinalizationError). atexit runs
# while threads can still be joined — covers scripts, pytest and a lifespan
# that never reached its shutdown half.
atexit.register(close)


@contextmanager
def connect() -> Iterator[Any]:
    with _get_pool().connection() as conn:
        yield conn


@contextmanager
def transaction() -> Iterator[Any]:
    with _get_pool().connection() as conn, conn.transaction():
        yield conn


def run(sql: str, params: tuple | dict = (), *, fetch: bool = False) -> list[tuple]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if fetch and cur.description else []


def rows(sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
    from psycopg.rows import dict_row

    with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else []


def rowcount(sql: str, params: tuple | dict = ()) -> int:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount


async def arun(sql: str, params: tuple | dict = (), *, fetch: bool = False) -> list[tuple]:
    return await asyncio.to_thread(run, sql, params, fetch=fetch)


async def arows(sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
    return await asyncio.to_thread(rows, sql, params)


async def arow(sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
    out = await arows(sql, params)
    return out[0] if out else None


async def arowcount(sql: str, params: tuple | dict = ()) -> int:
    return await asyncio.to_thread(rowcount, sql, params)


# ───────────────────────────── migrations ─────────────────────────────


def migration_files(root: Path = MIGRATIONS_DIR) -> list[tuple[str, Path]]:
    """(key, path) for every migration, in apply order. Key is the POSIX path
    relative to `root` — that string is what gets recorded.

    `core/` runs first: it creates the extensions (pgvector) other domains'
    tables use, and "aicore" sorts before "core" alphabetically — on a fresh
    database that order failed at aicore/001_kb.sql and left every table missing."""
    files = [p for p in root.glob("*/*.sql") if p.is_file()]
    return sorted(((p.relative_to(root).as_posix(), p) for p in files),
                  key=lambda kp: (not kp[0].startswith("core/"), kp[0]))


def migrate(root: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations. Returns the keys applied this run."""
    applied_now: list[str] = []
    with connect() as conn:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {_MIGRATIONS_TABLE} ("
            " path TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_ID,))
        try:
            done = {r[0] for r in conn.execute(f"SELECT path FROM {_MIGRATIONS_TABLE}").fetchall()}
            for key, path in migration_files(root):
                if key in done:
                    continue
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute(f"INSERT INTO {_MIGRATIONS_TABLE} (path) VALUES (%s)", (key,))
                applied_now.append(key)
                logger.info("db_migration_applied", extra={"path": key})
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_ID,))
    return applied_now


def init() -> None:
    """Startup hook: run migrations. No-op without a database; never raises —
    the gateway must still come up to show the operator what is wrong."""
    if not enabled():
        logger.warning("db_not_configured")
        return
    try:
        migrate()
    except Exception:  # noqa: BLE001
        logger.warning("db_migrate_failed", exc_info=True)


def ping() -> bool:
    try:
        run("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        return False
