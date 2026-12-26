# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Server-side per-owner state store, backed by PostgreSQL (`rst_user_state`,
migration core/003).

Gives the UI durable, cross-device (and, for shared kinds, cross-operator) state
that previously lived only in each browser's localStorage:

  - triage cluster disposition — TEAM-shared so a mark by one operator is
    visible to the whole shift
  - persisted triage runs
  - query history, UI preferences
  - named saved queries

One row per (owner, kind, key):
    owner      — username, or "_shared" (no identity), or "_team"
    kind       — one of ALLOWED_KINDS
    key        — caller-chosen id (cluster_id / query id / "ui" / ...)
    value      — JSONB, any shape
    updated_at / updated_by — attribution for shared kinds

Without a database every call raises ApiError("db_not_configured"); the
frontend falls back to localStorage.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from . import db
from .api_errors import ApiError

logger = logging.getLogger("rst.user_state")

TABLE = "rst_user_state"

# Personal state is keyed to the SSO user (or "_shared" without SSO). Shared
# state is keyed to "_team" so the whole shift sees the same thing.
PERSONAL_KINDS = {"pref", "history", "saved_query"}
# Team-shared. A disposition or a saved rule is a shift-level fact: one analyst
# marking an alert as a false positive has to stop the next analyst re-opening
# it, and a rule crafted once should be there for everyone.
SHARED_KINDS = {"triage_status", "triage_result", "detection_rule", "alert_status"}
ALLOWED_KINDS = PERSONAL_KINDS | SHARED_KINDS

_SHARED_OWNER = "_team"
_ANON_OWNER = "_shared"


def owner_for(kind: str, user: dict[str, Any] | None) -> str:
    """Resolve the storage owner for a kind: shared kinds → the team bucket;
    personal kinds → the SSO username, or the anonymous bucket without SSO."""
    if kind in SHARED_KINDS:
        return _SHARED_OWNER
    name = (user or {}).get("username") if user else None
    return str(name) if name else _ANON_OWNER


def _shared_fallback_enabled() -> bool:
    """The dual-read period. Set RST_SHARED_BUCKET_FALLBACK=0 to end it."""
    return os.environ.get("RST_SHARED_BUCKET_FALLBACK", "").strip().lower() not in {
        "0", "false", "no",
    }


def read_owners(owner: str, kind: str) -> list[str]:
    """Owners to read for `owner`, newest bucket first.

    Everything written before identity existed under password login sits in
    `_shared`, because `current_user()` returned None and there was no name to
    file it under. Now that there is one, writes go to the named bucket — and
    if reads went only there, an existing deployment's history, prefs and saved
    queries would appear to vanish on the day it upgrades.

    So the first administrator also reads `_shared`: it is the account those
    documents were actually created by, the only one that existed. Nobody else
    inherits them, and writes never go back — each key migrates the first time
    it is touched.

    "First administrator" rather than "the configured account" because there is
    a user table now and the configured account is only its seed. On a
    deployment that upgraded, the two are the same name; on one that started
    fresh there is nothing in `_shared` to inherit either way.
    """
    if kind in SHARED_KINDS or owner == _ANON_OWNER or not _shared_fallback_enabled():
        return [owner]
    # Imported here rather than at module scope: user_db pulls in session_auth,
    # which pulls in the request/response types, and this module is imported
    # from the ES layer.
    from .user_db import first_admin

    return [owner, _ANON_OWNER] if owner == first_admin() else [owner]


def _require_db() -> None:
    if not db.enabled():
        raise ApiError("db_not_configured", 503)


# Any signed-in user, viewers included, may write personal state.
_MAX_VALUE_BYTES = 1024 * 1024
_MAX_PERSONAL_KEYS = 5000


async def put(owner: str, kind: str, key: str, value: Any, updated_by: str | None) -> None:
    _require_db()
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8", "surrogatepass")) > _MAX_VALUE_BYTES:
        raise ApiError("state_quota_exceeded", 413)
    if kind in PERSONAL_KINDS:
        row = await db.arow(f"SELECT count(*) AS n FROM {TABLE} WHERE owner = %s AND kind = %s AND key <> %s",
                            (owner, kind, key))
        if row and row["n"] >= _MAX_PERSONAL_KEYS:
            raise ApiError("state_quota_exceeded", 413)
    await db.arun(
        f"INSERT INTO {TABLE} (owner, kind, key, value, updated_at, updated_by)"
        " VALUES (%s, %s, %s, %s, now(), %s)"
        " ON CONFLICT (owner, kind, key) DO UPDATE SET value = EXCLUDED.value,"
        " updated_at = now(), updated_by = EXCLUDED.updated_by",
        (owner, kind, key, db.Json(value), updated_by or None),
    )


async def get(owner: str, kind: str, key: str) -> Any | None:
    _require_db()
    # Named bucket first, then the legacy one (read_owners order).
    for o in read_owners(owner, kind):
        row = await db.arow(
            f"SELECT value FROM {TABLE} WHERE owner = %s AND kind = %s AND key = %s",
            (o, kind, key),
        )
        if row is not None:
            return row["value"]
    return None


async def delete(owner: str, kind: str, key: str) -> bool:
    _require_db()
    # Deletes sweep the legacy bucket too. Otherwise removing an inherited
    # saved query would appear to succeed and the item would come straight back
    # on the next read.
    n = await db.arowcount(
        f"DELETE FROM {TABLE} WHERE owner = ANY(%s) AND kind = %s AND key = %s",
        (read_owners(owner, kind), kind, key),
    )
    return n > 0


async def list_items(owner: str, kind: str, *, size: int = 1000) -> list[dict[str, Any]]:
    _require_db()
    # A key already migrated to the named bucket also still exists in the legacy
    # one until it is next written; show it once, the newer of the two.
    rows = await db.arows(
        f"SELECT DISTINCT ON (key) key, value, updated_at, updated_by FROM {TABLE}"
        " WHERE owner = ANY(%s) AND kind = %s ORDER BY key, updated_at DESC",
        (read_owners(owner, kind), kind),
    )
    rows.sort(key=lambda r: r["updated_at"], reverse=True)
    return [
        {
            "key": r["key"],
            "value": r["value"],
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
            "updated_by": r["updated_by"],
        }
        for r in rows[: max(1, min(size, 5000))]
    ]
