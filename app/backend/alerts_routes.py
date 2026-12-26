# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Real-time alerts API — Alertmanager is the source.

    GET /api/alerts              history (PostgreSQL), newest first; live
                                 Alertmanager answer when no database
    GET /api/alerts/stats        severity / alertname / state mix + arrivals
    GET /api/alerts/stream       SSE: every change the poll loop sees
    GET /api/alerts/sync/status  poll loop health
    POST /api/alerts/ack         first human action on alerts (MTTA)
    GET /api/alerts/mtt          MTTA / MTTR over a window (alerts.metrics)
    GET /api/alerts/{fp}         one alert

Static paths are declared before `/api/alerts/{fp}`: FastAPI matches in order.
Read-only; the only write Copilot makes to Alertmanager is silences
(silences_routes).
"""

from __future__ import annotations

import asyncio
import json
import time
import logging
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import alertmanager_client as am
from . import audit, db
from . import audit_actions as A
from .alerts import broker, metrics, store, sync
from .api_errors import ApiError
from .auth import current_user, still_signed_in

logger = logging.getLogger("rst.alerts.routes")

router = APIRouter(tags=["alerts"])

_SSE_PING_SECONDS = 15.0


async def _live(severity: str | None = None) -> list[dict[str, Any]]:
    try:
        out = [store.normalize(a) for a in await am.alerts()]
    except am.SourceError as e:
        raise ApiError("alertmanager_unreachable", 502, reason=e) from e
    out.sort(key=lambda a: a.get("starts_at") or "", reverse=True)
    return [a for a in out if not severity or a["severity"] == severity]


@router.get("/api/alerts")
async def list_alerts(limit: int = 100, severity: str | None = None, state: str | None = None,
                      rule: str | None = None, q: str | None = None, before: str | None = None,
                      since: str | None = None, until: str | None = None) -> dict[str, Any]:
    if not db.enabled():
        return {"alerts": (await _live(severity))[:limit], "history": False}
    alerts = await asyncio.to_thread(
        store.list_alerts, limit=limit, severity=severity, state=state, rule=rule, q=q,
        before=before, since=since, until=until)
    return {"alerts": alerts, "history": True}


@router.get("/api/alerts/stats")
async def alerts_stats(rule: str | None = None, since: str | None = None,
                       until: str | None = None) -> dict[str, Any]:
    """Ignores severity on purpose: the severity mix is what it draws."""
    if not db.enabled():
        return store.summarize(await _live())
    try:
        return store.summarize(await asyncio.to_thread(store.stats_rows, rule=rule, since=since,
                                                       until=until))
    except Exception as e:  # noqa: BLE001
        raise ApiError("alerts_aggregate_failed", 502, reason=e) from e


@router.get("/api/alerts/stream")
async def stream_alerts(request: Request) -> StreamingResponse:
    """SSE feed of alert changes. Unmasked — the operator's own UI."""
    async def event_gen():
        q = broker.subscribe()
        checked = time.monotonic()
        try:
            yield ": connected\n\n"
            while not await request.is_disconnected():
                # The login gate ran once, when the stream was opened: end it after a
                # sign-out or a disabled account.
                if time.monotonic() - checked >= _SSE_PING_SECONDS:
                    checked = time.monotonic()
                    if not await asyncio.to_thread(still_signed_in, request):
                        break
                try:
                    alert = await asyncio.wait_for(q.get(), timeout=_SSE_PING_SECONDS)
                    yield f"data: {json.dumps(alert, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            broker.unsubscribe(q)

    return StreamingResponse(event_gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no",
    })


@router.get("/api/alerts/sync/status")
async def sync_status() -> dict[str, Any]:
    return sync.status()


class AckBody(BaseModel):
    fingerprints: list[str] = Field(..., min_length=1, max_length=500)


@router.post("/api/alerts/ack")
async def ack(body: AckBody, request: Request) -> dict[str, Any]:
    """Called when someone dispositions alerts (alerts page) or a triage
    cluster. Keeps the first timestamp; viewers are stopped by the role gate."""
    if not db.enabled():
        return {"acked": 0}
    user = current_user(request)
    n = await asyncio.to_thread(store.ack, body.fingerprints, (user or {}).get("username"))
    if n:
        audit.fire_and_forget(audit.write_event(A.ALERT_ACK, user=user,
                                                extra={"fingerprints": body.fingerprints[:50], "acked": n}))
    return {"acked": n}


@router.get("/api/alerts/mtt")
async def mtt(since: str | None = None, until: str | None = None, by: str | None = None) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(metrics.mtta_mttr, since, until, by)
    except ValueError as e:
        raise ApiError("invalid_request", reason=e) from e


@router.get("/api/alerts/{fingerprint}")
async def get_alert(fingerprint: str) -> dict[str, Any]:
    if db.enabled():
        alert = await asyncio.to_thread(store.get_alert, fingerprint)
    else:
        alert = next((a for a in await _live() if a["fingerprint"] == fingerprint), None)
    if alert is None:
        raise ApiError("alert_not_found", 404)
    return alert
