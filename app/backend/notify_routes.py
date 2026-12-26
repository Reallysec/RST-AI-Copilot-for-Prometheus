# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notify API (/api/notify/*): delivery targets, SMTP, report schedule, delivery
log and retry.

Scope: this product only delivers what the AI produced — investigation
conclusions and the daily / weekly / monthly reports. Alert routing stays in
Alertmanager.

Reads are open to any signed-in user; every write is admin-only (targets and
SMTP hold credentials) and audited. The middleware only blocks viewers on
non-GET methods, so the admin check lives here.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import audit, audit_actions as acts
from .api_errors import ApiError
from .auth import current_user, require_admin
from .notify import channels, config, outbox
from .notify import payload as payload_mod
from .notify.errors import ChannelError

router = APIRouter(tags=["notify"])


class ScheduleIn(BaseModel):
    periods: list[str] = []
    hour: int = 9
    tz: str = "Asia/Shanghai"


class TargetIn(BaseModel):
    id: str | None = None
    channel: str = "feishu"
    name: str
    webhook_url: str = ""
    recipients: list[str] = []
    secret: str | None = None
    clear_secret: bool = False
    periods: list[str] = []
    findings: bool = False
    finding_severity: str = "warning"
    escalations: bool = True
    enabled: bool = True


class SmtpIn(BaseModel):
    host: str
    port: int = 587
    security: str = "starttls"
    username: str = ""
    password: str | None = None
    clear_password: bool = False
    from_addr: str
    from_name: str = ""


def _audit(request: Request, action: str, outcome: str = "success", **extra: Any) -> None:
    audit.fire_and_forget(audit.write_event(
        action, user=current_user(request), outcome=outcome, extra=extra or None))


async def _write(request: Request, action: str, fn, **extra: Any):
    require_admin(request)
    try:
        out = await fn()
    except ApiError as e:
        _audit(request, action, "error", error=e.code, **extra)
        raise
    except ValueError as e:
        _audit(request, action, "error", **extra)
        raise ApiError("invalid_request", reason=e)
    _audit(request, action, **extra)
    return out


@router.get("/api/notify/config")
async def get_notify_config() -> dict[str, Any]:
    return await config.get_config(redact=True)


@router.put("/api/notify/schedule")
async def put_schedule(body: ScheduleIn, request: Request) -> dict[str, Any]:
    return await _write(request, acts.NOTIFY_SCHEDULE_SAVE, lambda: config.save_schedule(body.model_dump()),
                        periods=body.periods, hour=body.hour)


@router.post("/api/notify/targets")
async def upsert_target(body: TargetIn, request: Request) -> dict[str, Any]:
    return await _write(request, acts.NOTIFY_TARGET_SAVE, lambda: config.upsert_target(body.model_dump()),
                        channel=body.channel, name=body.name)


@router.delete("/api/notify/targets/{target_id}")
async def delete_target(target_id: str, request: Request) -> dict[str, Any]:
    require_admin(request)
    if not await config.delete_target(target_id):
        raise ApiError("notify_target_not_found", 404)
    _audit(request, acts.NOTIFY_TARGET_DELETE, target_id=target_id)
    return await config.get_config(redact=True)


@router.put("/api/notify/smtp")
async def put_smtp(body: SmtpIn, request: Request) -> dict[str, Any]:
    return await _write(request, acts.NOTIFY_SMTP_SAVE, lambda: config.save_smtp(body.model_dump()), host=body.host)


@router.post("/api/notify/deliveries/{delivery_id}/retry")
async def retry_delivery(delivery_id: str, request: Request) -> dict[str, Any]:
    require_admin(request)
    if not await outbox.requeue(delivery_id):
        raise ApiError("delivery_not_retryable", 409)
    _audit(request, acts.NOTIFY_DELIVERY_RETRY, delivery_id=delivery_id)
    return {"ok": True}


@router.post("/api/notify/targets/{target_id}/test")
async def test_target(target_id: str, request: Request) -> dict[str, Any]:
    """Send a sample message now, bypassing the outbox — a connectivity probe."""
    require_admin(request)
    target = await config.get_target_raw(target_id)
    if target is None:
        raise ApiError("notify_target_not_found", 404)
    kind = target.get("channel")
    try:
        await channels.send(kind, target, channels.render(kind, payload_mod.sample()))
        result: dict[str, Any] = {"ok": True}
    except ChannelError as e:
        # Unreachable is a normal answer here, not a 500 — the UI shows the text.
        result = {"ok": False, "error": outbox._scrub(e)}
    _audit(request, acts.NOTIFY_TARGET_TEST, "success" if result["ok"] else "error", target_id=target_id)
    return result


@router.get("/api/notify/deliveries")
async def list_deliveries(kind: str | None = None, status: str | None = None,
                          ref: str | None = None, limit: int = 50) -> dict[str, Any]:
    return {"deliveries": await outbox.list_deliveries(kind=kind, status=status, ref=ref, limit=limit)}
