# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Generation-quality store: failed cases (👎 / repeat-ask) and corrections.

PostgreSQL (migration platform/001). Replaces eval/failed_cases.yaml, which
was rewritten whole on every POST and only readable on the gateway host.
Best-effort on write — feedback sits off the answer path, so no database means
"not recorded", never a failed request.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from . import db

logger = logging.getLogger("rst.feedback_store")

# Keep the newest N failed cases; an unauthenticated feedback loop must not
# grow the table without bound.
MAX_CASES = 5000
_TEXT_MAX = 4000


def _clip(v: Any) -> str | None:
    return None if v is None else str(v)[:_TEXT_MAX]


def _iso(ts: Any) -> str | None:
    return ts.isoformat() if isinstance(ts, datetime) else ts


async def add_failed_case(record: dict[str, Any], owner: str | None = None) -> None:
    if not db.enabled():
        logger.warning("failed_case_not_recorded_no_database")
        return
    try:
        await db.arun(
            "INSERT INTO rst_failed_cases (owner, signal, question, doc) VALUES (%s, %s, %s, %s)",
            (owner, record.get("signal") or ("negative" if not record.get("correct") else "correction"),
             _clip(record.get("question")), db.Json(record)),
        )
        await db.arun(
            "DELETE FROM rst_failed_cases WHERE id <= "
            "(SELECT id FROM rst_failed_cases ORDER BY id DESC OFFSET %s LIMIT 1)",
            (MAX_CASES,),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("failed_case_write_failed", extra={"error": str(e)[:200]})


# Records written before the PromQL rename used the Elastic-era keys.
_LEGACY_KEYS = {"dsl": "promql", "suggested_dsl": "suggested_promql", "dsl_was_edited": "promql_was_edited"}


def _compat_case(doc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in doc.items() if k != "index" and k not in _LEGACY_KEYS}
    for old, new in _LEGACY_KEYS.items():
        if new not in out and old in doc:
            out[new] = doc[old]
    return out


async def list_failed_cases(limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """Newest first: {"total", "cases": [{id, ...record}]}."""
    if not db.enabled():
        return {"total": 0, "cases": []}
    limit, offset = max(1, min(limit, 500)), max(0, offset)
    total = (await db.arow("SELECT count(*) AS n FROM rst_failed_cases"))["n"]
    rows = await db.arows(
        "SELECT id, ts, doc FROM rst_failed_cases ORDER BY id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    )
    cases = [{**_compat_case(r["doc"] or {}), "id": r["id"],
              "timestamp": (r["doc"] or {}).get("timestamp") or _iso(r["ts"])} for r in rows]
    return {"total": total, "cases": cases}


async def delete_failed_case(case_id: int) -> bool:
    if not db.enabled():
        return False
    return await db.arowcount("DELETE FROM rst_failed_cases WHERE id = %s", (case_id,)) > 0


async def record_correction(outcome: str, correction: str, *, owner: str | None = None,
                            question: str | None = None, title: str | None = None,
                            content: str | None = None, kb_doc_id: str | None = None) -> None:
    if not db.enabled():
        return
    try:
        await db.arun(
            "INSERT INTO rst_corrections (owner, outcome, correction, question, title, content, kb_doc_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (owner, outcome, _clip(correction) or "", _clip(question), title, content, kb_doc_id),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("correction_record_failed", extra={"error": str(e)[:200]})


async def list_corrections(limit: int = 50, offset: int = 0) -> dict[str, Any]:
    if not db.enabled():
        return {"total": 0, "items": []}
    limit, offset = max(1, min(limit, 500)), max(0, offset)
    total = (await db.arow("SELECT count(*) AS n FROM rst_corrections"))["n"]
    rows = await db.arows(
        "SELECT id, ts, owner, outcome, correction, question, title, content, kb_doc_id "
        "FROM rst_corrections ORDER BY id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    )
    return {"total": total, "items": [{**r, "ts": _iso(r["ts"])} for r in rows]}
