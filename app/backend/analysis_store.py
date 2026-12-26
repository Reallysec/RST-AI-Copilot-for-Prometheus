# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Analysis archive — persist investigation & triage results for later review.

PostgreSQL (`rst_analysis`, migration core/003), best-effort: a database
hiccup (or no database) degrades to "not recorded", never a failed analysis
response. Owner isolation and TTL mirror conversation.py.
"""

import logging
import os
import time
import uuid
from typing import Any

from . import db, output_lang, user_db

logger = logging.getLogger("rst.analysis")

SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]


TABLE = "rst_analysis"


def _ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_ANALYSIS_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 30 * 86400


# 归属判定在 `user_db` 里 —— 这两个存储各写过一份一模一样的，而那一份要知道
# 「这个部署配没配用户表」才能决定空 owner 放不放行。
_owner_matches = user_db.owner_matches


def _clip(s: Any, n: int) -> str:
    return (str(s) if s is not None else "")[:n]


def _max_severity(sevs: list[Any]) -> str:
    best = "info"
    for s in sevs:
        if s in SEVERITY_ORDER and SEVERITY_ORDER.index(s) > SEVERITY_ORDER.index(best):
            best = s
    return best


def _derive(kind: str, doc: dict) -> dict:
    if not isinstance(doc, dict):
        doc = {}
    if kind == "triage":
        clusters = doc.get("clusters") if isinstance(doc.get("clusters"), list) else []
        total = doc.get("total_clusters")
        n = total if isinstance(total, int) else len(clusters)
        top = clusters[0] if clusters else {}
        return {
            "title": output_lang.t(f"{n} 个 cluster 分诊", f"Triage of {n} clusters"),
            "summary": _clip(top.get("recommendation"), 400),
            "severity": _max_severity([c.get("severity") for c in clusters if isinstance(c, dict)]),
            "subject": {"type": "triage", "value": f"{n} clusters"},
        }
    if kind == "result_explain":
        # A query-result interpretation. `log_type` is the model's one-line
        # verdict on the result set ("认证失败统计", "无攻击相关有效信号"), which
        # is the most useful thing to show in an archive list.
        sev = doc.get("severity")
        return {
            "title": _clip(doc.get("log_type"), 40) or output_lang.t("查询结果解读", "Result interpretation"),
            "summary": _clip(doc.get("summary"), 400),
            "severity": sev if sev in SEVERITY_ORDER else "info",
            "subject": {"type": "query", "value": _clip(doc.get("question"), 120)},
        }
    # investigation
    assets = doc.get("affected_targets") or doc.get("affected_assets")
    assets = assets if isinstance(assets, list) else []
    first = assets[0] if assets and isinstance(assets[0], dict) else {}
    sev = doc.get("severity")
    return {
        "title": _clip(doc.get("alert_type") or doc.get("summary"), 40) or "unknown",
        "summary": _clip(doc.get("summary"), 400),
        "severity": sev if sev in SEVERITY_ORDER else "info",
        "subject": {"type": _clip(first.get("type"), 20) or "unknown",
                    "value": _clip(first.get("id"), 120)},
    }


async def record(kind: str, doc: dict, owner: str | None = None) -> str | None:
    from .field_masking import current_mode

    if not db.enabled():
        return None
    rec_id = uuid.uuid4().hex
    d = _derive(kind, doc)
    subject = d.get("subject") or {}
    try:
        await db.arun(
            f"INSERT INTO {TABLE} (id, kind, created_at, owner, masking_mode, degraded,"
            " title, summary, severity, subject_type, subject_value, payload)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                rec_id, kind, time.time(), owner, current_mode(),
                bool(doc.get("degraded")) if isinstance(doc, dict) else False,
                d["title"], d["summary"], d["severity"],
                subject.get("type"), subject.get("value"), db.Json(doc),
            ),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis record failed ({kind}): {e}")
        return None
    return rec_id


_COLUMNS = ("id, kind, created_at, owner, masking_mode, degraded, title, summary,"
            " severity, subject_type, subject_value")


def _summary(row: dict) -> dict:
    return {
        "id": row["id"], "kind": row["kind"], "created_at": row["created_at"],
        "title": row["title"], "summary": row["summary"], "severity": row["severity"],
        "subject": {"type": row["subject_type"], "value": row["subject_value"]},
    }


def _like(term: str) -> str:
    """ILIKE pattern matching `term` literally (backslash is ILIKE's escape)."""
    for ch in ("\\", "%", "_"):
        term = term.replace(ch, "\\" + ch)
    return f"%{term}%"


def _expired(created_at: Any) -> bool:
    try:
        return (time.time() - float(created_at)) > _ttl_seconds()
    except (TypeError, ValueError):
        return False


async def list_records(
    kind: str | None,
    limit: int,
    before: float | None,
    owner: str | None,
    q: str | None = None,
    since: float | None = None,
) -> dict:
    if not db.enabled():
        return {"total": 0, "records": []}
    # TTL 是硬下界：过期的记录一律不返回，`since` 只能在它之上再收窄，不能放宽。
    lo = time.time() - _ttl_seconds()
    if since is not None:
        lo = max(lo, since)
    where, params = ["created_at >= %s"], [lo]
    if before is not None:
        where.append("created_at < %s")
        params.append(before)
    if owner is not None:
        where.append("owner = %s")
        params.append(owner)
    if kind:
        where.append("kind = %s")
        params.append(kind)
    # 只搜 title + summary —— 归档列表上能看见的就是这两样。每个词都要命中（AND）。
    for term in (q or "").split():
        where.append("(title ILIKE %s OR summary ILIKE %s)")
        params += [_like(term), _like(term)]
    w = " AND ".join(where)
    try:
        total = (await db.arun(f"SELECT count(*) FROM {TABLE} WHERE {w}", tuple(params),
                               fetch=True))[0][0]
        rows = await db.arows(
            f"SELECT {_COLUMNS} FROM {TABLE} WHERE {w} ORDER BY created_at DESC LIMIT %s",
            (*params, limit),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis list failed: {e}")
        return {"total": 0, "records": []}
    return {"total": total, "records": [_summary(r) for r in rows]}


async def get_record(rec_id: str, owner: str | None = None) -> dict | None:
    if not db.enabled():
        return None
    try:
        row = await db.arow(f"SELECT {_COLUMNS}, payload FROM {TABLE} WHERE id = %s", (rec_id,))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis get failed ({rec_id}): {e}")
        return None
    if row is None or not _owner_matches(row["owner"], owner) or _expired(row["created_at"]):
        return None
    out = _summary(row)
    out.update(owner=row["owner"], masking_mode=row["masking_mode"],
               degraded=row["degraded"], payload=row["payload"])
    return out
