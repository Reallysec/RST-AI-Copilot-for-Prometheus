# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alertmanager silences: list, create, expire. The one thing Copilot writes to
Alertmanager (hard rule 7).

    GET    /api/silences                    ?state=active|pending|expired
    POST   /api/silences                    {matchers | fingerprint, duration_hours | ends_at, comment}
    DELETE /api/silences/{id}

Create and delete are non-GET, so the role middleware already keeps viewers
out (operator and above). Both write an audit event, failed attempts too.
`createdBy` is always the signed-in user — never taken from the body.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import alertmanager_client as am
from . import audit, db
from . import audit_actions as A
from .alerts import store
from .api_errors import ApiError
from .auth import current_user

router = APIRouter(tags=["silences"])

# Labels that make a silence from an alert too narrow to be useful (they change
# per evaluation or per Prometheus replica) — left out of the matchers.
_SKIP_LABELS = {"prometheus", "prometheus_replica", "__name__"}
_MAX_HOURS = 24 * 30


class Matcher(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    value: str = Field(..., max_length=1000)
    isRegex: bool = False
    isEqual: bool = True


class SilenceRequest(BaseModel):
    matchers: list[Matcher] | None = Field(default=None, max_length=30)
    # Silence exactly this alert: matchers = its labels.
    fingerprint: str | None = Field(default=None, max_length=64)
    duration_hours: float | None = Field(default=None, gt=0, le=_MAX_HOURS)
    ends_at: datetime | None = None
    comment: str = Field(..., min_length=1, max_length=1000)


def _username(request: Request) -> str:
    return str((current_user(request) or {}).get("username") or "rst-copilot")


@router.get("/api/silences")
async def list_silences(state: str | None = None) -> dict[str, Any]:
    try:
        items = await am.silences()
    except am.SourceError as e:
        raise ApiError("alertmanager_unreachable", 502, reason=e) from e
    if state:
        items = [s for s in items if (s.get("status") or {}).get("state") == state]
    items.sort(key=lambda s: s.get("startsAt") or "", reverse=True)
    return {"silences": items}


async def _alert_matchers(fingerprint: str) -> list[dict[str, Any]]:
    alert = None
    if db.enabled():
        alert = await asyncio.to_thread(store.get_alert, fingerprint)
    if alert is None:
        live = await am.alerts()
        alert = next((store.normalize(a) for a in live if a.get("fingerprint") == fingerprint), None)
    if alert is None:
        raise ApiError("alert_not_found", 404)
    return [{"name": k, "value": v} for k, v in sorted(alert["labels"].items())
            if k not in _SKIP_LABELS]


@router.post("/api/silences")
async def create_silence(req: SilenceRequest, request: Request) -> dict[str, Any]:
    user = current_user(request)
    matchers = ([m.model_dump() for m in req.matchers] if req.matchers
                else await _alert_matchers(req.fingerprint) if req.fingerprint else [])
    if not matchers:
        raise ApiError("silence_invalid", reason="matchers or fingerprint required")
    hours = None if req.ends_at else (req.duration_hours or 2)
    start = time.perf_counter()
    outcome, error, sid = "success", None, ""
    try:
        sid = await am.create_silence(
            matchers, ends_at=req.ends_at,
            duration=None if req.ends_at else timedelta(hours=req.duration_hours or 2),
            created_by=_username(request), comment=req.comment)
    except ValueError as e:
        outcome, error = "error", str(e)
        raise ApiError("silence_invalid", reason=e) from e
    except am.SourceError as e:
        outcome, error = "error", str(e)
        raise ApiError("silence_failed", 502, reason=e) from e
    finally:
        audit.fire_and_forget(audit.write_event(
            A.SILENCE_CREATE, index=sid or None, user=user, outcome=outcome, error=error,
            duration_ms=int((time.perf_counter() - start) * 1000),
            extra={"matchers": matchers, "duration_hours": hours,
                   "ends_at": req.ends_at.isoformat() if req.ends_at else None,
                   "comment": req.comment, "fingerprint": req.fingerprint},
        ))
    return {"silenceID": sid, "matchers": matchers}


@router.delete("/api/silences/{silence_id}")
async def expire_silence(silence_id: str, request: Request) -> dict[str, Any]:
    user = current_user(request)
    outcome, error = "success", None
    try:
        await am.delete_silence(silence_id)
    except am.SourceError as e:
        outcome, error = "error", str(e)
        raise ApiError("silence_failed", 502 if not e.status or e.status >= 500 else 404,
                       reason=e) from e
    finally:
        audit.fire_and_forget(audit.write_event(
            A.SILENCE_EXPIRE, index=silence_id, user=user, outcome=outcome, error=error))
    return {"ok": True}
