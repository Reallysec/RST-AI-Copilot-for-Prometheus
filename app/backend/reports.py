# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network-operations report (daily / weekly / monthly) and its archive.

NOT `incident_report.py` — that one renders one alert's incident report
(`/api/report/incident`). This module and the `report_*` helpers are the
periodic one (`/api/reports/*`).

Sections come from Prometheus / Alertmanager (report_agg) and the analysis
archive; every generated report — on demand or scheduled — is archived in
PostgreSQL (`rst_reports`, migration delivery/001).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db, llm_router, output_lang, report_agg, report_render
from . import license_state as ls
from .api_errors import ApiError

logger = logging.getLogger("rst.reports")

TABLE = "rst_reports"

PERIODS = {
    # label is a (zh, en) pair, resolved with output_lang.t at generate time.
    "daily": (("过去 24 小时", "Last 24 hours"), timedelta(days=1)),
    "weekly": (("过去 7 天", "Last 7 days"), timedelta(days=7)),
    "monthly": (("过去 30 天", "Last 30 days"), timedelta(days=30)),
}


async def generate(period: str = "daily", *, include_health: bool = False,
                   end: datetime | None = None,
                   start: datetime | None = None) -> dict[str, Any]:
    """Aggregate one report over the ``period``-long window ending at ``end``.

    ``end`` defaults to now. The scheduler passes a past instant when it catches
    up a boundary it missed, so a report filed under Tuesday holds Tuesday's
    data. ``start`` gives an arbitrary range (custom range in the UI); then the
    label says the range instead of "Last 24 hours".
    """
    if period not in PERIODS:
        raise ValueError(f"unknown period '{period}'; expected daily / weekly / monthly")
    label_pair, delta = PERIODS[period]
    label = output_lang.t(*label_pair)
    now = datetime.now(timezone.utc)
    window_end = end.astimezone(timezone.utc) if end else now
    if start is not None:
        window_start = start.astimezone(timezone.utc)
        if window_start >= window_end:
            raise ApiError("start_after_end")
        label = f"{window_start:%Y-%m-%d %H:%M} → {window_end:%Y-%m-%d %H:%M}"
    else:
        window_start = window_end - delta

    a, ln, er, av, cap, f = await asyncio.gather(
        report_agg.alerts_overview(window_start, window_end),
        report_agg.top_links(window_start, window_end),
        report_agg.interface_errors(window_start, window_end),
        report_agg.device_availability(window_start, window_end),
        report_agg.capacity_risk(window_start, window_end),
        report_agg.ai_findings(window_start, window_end),
    )
    summary = {"alerts": a, "links": ln, "errors": er, "availability": av, "capacity": cap, "findings": f}
    ctx = {"period": period, "label": label, "generated_at": now.isoformat(),
           "start_at": window_start.isoformat(), "end_at": window_end.isoformat(), **summary}
    degraded = report_agg.collect_degraded(ctx)
    if degraded:
        logger.warning("report_degraded", extra={"period": period, "sources": [d["source"] for d in degraded]})

    result: dict[str, Any] = {
        "period": period, "label": label, "generated_at": now.isoformat(),
        "start_at": window_start.isoformat(), "end_at": window_end.isoformat(),
        "markdown": report_render.assemble_markdown(ctx),
        "summary": summary, "degraded": degraded,
        "license_status": ls.get_state().get("status"),
    }
    if include_health:
        result["health"] = await health_snapshot()
    return result


async def health_snapshot() -> dict[str, Any]:
    """Data-source and provider posture at generation time, no LLM call."""
    from . import alertmanager_client, prom_client

    async def ok(fn) -> bool:
        try:
            return bool((await asyncio.wait_for(fn(), 10)).get("ok"))
        except Exception:  # noqa: BLE001
            return False

    prom_ok, am_ok = await asyncio.gather(ok(prom_client.test_connection), ok(alertmanager_client.test_connection))
    lic = ls.get_state()
    return {
        "prometheus": prom_ok,
        "alertmanager": am_ok,
        "license_status": lic.get("status"),
        "providers": [
            {"id": p["id"], "enabled": p["enabled"], "total_failures": p.get("total_failures", 0)}
            for p in llm_router.get_router().status().get("providers", [])
        ],
    }


# ───────────────────────────── archive ─────────────────────────────

_LIST_COLS = ("id, period, source, boundary_key, generated_at, start_at, end_at, label, created_by,"
              " degraded, health")


def _row(r: dict) -> dict[str, Any]:
    out = dict(r)
    for k in ("generated_at", "start_at", "end_at"):
        if isinstance(out.get(k), datetime):
            out[k] = out[k].isoformat()
    return out


async def save(report: dict[str, Any], *, source: str = "manual", created_by: str | None = None) -> int | None:
    """Archive an on-demand report. Best-effort: no database → not archived."""
    if not db.enabled():
        return None
    try:
        row = await db.arow(
            f"INSERT INTO {TABLE} (period, source, generated_at, start_at, end_at, label, created_by,"
            " summary, health, degraded, markdown) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (report["period"], source, report["generated_at"], report["start_at"], report["end_at"],
             report.get("label"), created_by, db.Json(report.get("summary")), db.Json(report.get("health")),
             db.Json(report.get("degraded") or []), report.get("markdown")))
    except Exception as e:  # noqa: BLE001
        logger.warning("report_archive_failed", extra={"error": str(e)[:200]})
        return None
    return row["id"] if row else None


async def list_archived(period: str | None = None, limit: int = 30, source: str | None = None) -> list[dict]:
    """Recent completed reports, newest first (no markdown body)."""
    if not db.enabled():
        return []
    where, params = ["status = 'complete'"], []
    if period in PERIODS:
        where.append("period = %s")
        params.append(period)
    if source in ("manual", "scheduled"):
        where.append("source = %s")
        params.append(source)
    rows = await db.arows(
        f"SELECT {_LIST_COLS} FROM {TABLE} WHERE {' AND '.join(where)} ORDER BY generated_at DESC LIMIT %s",
        (*params, max(1, min(int(limit), 200))))
    return [_row(r) for r in rows]


async def get_archived(report_id: int) -> dict | None:
    if not db.enabled():
        return None
    r = await db.arow(f"SELECT {_LIST_COLS}, summary, markdown FROM {TABLE}"
                      " WHERE id = %s AND status = 'complete'", (report_id,))
    return _row(r) if r else None
