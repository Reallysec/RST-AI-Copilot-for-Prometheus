# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network-operations API.

Inventory      /api/network/inventory/*      (writes: operator+, via the method gate in auth)
Device context /api/network/devices/{instance}/context
Posture        /api/network/posture
Coverage       /api/network/coverage
Capacity       /api/network/capacity, /api/network/capacity/history
Noise          /api/network/noise
Prometheus     /metrics/inventory            (scrape; same token rule as /metrics)

Every write is audited. Capacity is Enterprise (editions.CAPACITY_FORECAST,
gated with feature_unlock.require); inventory, noise,
posture and coverage are free.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from .. import audit, db, editions, feature_unlock, prom_client, report_agg
from ..api_errors import ApiError
from ..auth import current_user
from . import context, coverage, discovery, export, noise, posture, store, vendors

logger = logging.getLogger("rst.network.api")
router = APIRouter(tags=["network"])

# The forecast is Enterprise; None in the open source build. Reports' capacity section
# uses it too (report_agg gates it on the license).
capacity = feature_unlock.load_ee("capacity")
if capacity is not None:
    report_agg.register_capacity_provider(capacity.for_report)

CSV_MAX_BYTES = 2 * 1024 * 1024


def _need_db() -> None:
    if not db.enabled():
        raise ApiError("network_db_required", 503)


def _audit(request: Request, action: str, **extra: Any) -> None:
    audit.fire_and_forget(audit.write_event(action, user=current_user(request), extra=extra or None))


async def _source(coro):
    try:
        return await coro
    except prom_client.SourceError as e:
        raise ApiError("network_source_failed", 502, reason=str(e)) from e


# ───────────────────────────── inventory ─────────────────────────────


class DeviceFields(BaseModel):
    hostname: str | None = Field(None, max_length=255)
    mgmt_ip: str | None = Field(None, max_length=64)
    vendor: str | None = Field(None, max_length=64)
    model: str | None = Field(None, max_length=128)
    role: str | None = Field(None, max_length=32)
    site: str | None = Field(None, max_length=128)
    rack: str | None = Field(None, max_length=128)
    owner: str | None = Field(None, max_length=255)
    ha_configured: bool | None = None
    monitored: bool | None = None


class DeviceCreate(DeviceFields):
    instance: str = Field(..., min_length=1, max_length=255)


class PolicyBody(BaseModel):
    policy: str


class CapacityBody(BaseModel):
    model: str = Field(..., min_length=1, max_length=128)
    max_sessions: int = Field(..., gt=0, le=10**12)


def _check_role(role: str | None) -> None:
    if role and role not in vendors.ROLES:
        raise ApiError("network_bad_input", 400, reason=f"role must be one of {', '.join(vendors.ROLES)}")


@router.get("/api/network/inventory/devices")
async def list_devices() -> dict[str, Any]:
    _need_db()
    return {"devices": await asyncio.to_thread(store.list_devices)}


@router.post("/api/network/inventory/devices")
async def create_device(body: DeviceCreate, request: Request) -> dict[str, Any]:
    _need_db()
    _check_role(body.role)
    instance = body.instance.strip()
    if await asyncio.to_thread(store.get_device, instance):
        raise ApiError("network_device_exists", 409, instance=instance)
    dev = await asyncio.to_thread(store.create_device, instance,
                                  body.model_dump(exclude={"instance"}, exclude_none=True))
    _audit(request, "network_device_create", instance=instance)
    return dev


@router.get("/api/network/inventory/devices/{instance}")
async def get_device(instance: str) -> dict[str, Any]:
    _need_db()
    dev = await asyncio.to_thread(store.get_device, instance)
    if not dev:
        raise ApiError("network_device_not_found", 404, instance=instance)
    dev["interfaces"] = await asyncio.to_thread(store.list_interfaces, instance)
    return dev


@router.patch("/api/network/inventory/devices/{instance}")
async def update_device(instance: str, body: DeviceFields, request: Request) -> dict[str, Any]:
    _need_db()
    _check_role(body.role)
    fields = body.model_dump(exclude_none=True)
    dev = await asyncio.to_thread(store.update_device, instance, fields)
    if not dev:
        raise ApiError("network_device_not_found", 404, instance=instance)
    _audit(request, "network_device_update", instance=instance, fields=sorted(fields))
    return dev


@router.delete("/api/network/inventory/devices/{instance}")
async def delete_device(instance: str, request: Request) -> dict[str, Any]:
    _need_db()
    if not await asyncio.to_thread(store.delete_device, instance):
        raise ApiError("network_device_not_found", 404, instance=instance)
    _audit(request, "network_device_delete", instance=instance)
    return {"ok": True}


@router.put("/api/network/inventory/devices/{instance}/interfaces/{if_index}/policy")
async def set_policy(instance: str, if_index: str, body: PolicyBody, request: Request) -> dict[str, Any]:
    _need_db()
    if body.policy not in store.POLICIES:
        raise ApiError("network_bad_input", 400, reason=f"policy must be one of {', '.join(store.POLICIES)}")
    if not await asyncio.to_thread(store.set_interface_policy, instance, if_index, body.policy):
        raise ApiError("network_interface_not_found", 404, instance=instance, if_index=if_index)
    _audit(request, "network_interface_policy", instance=instance, if_index=if_index, policy=body.policy)
    return {"ok": True}


@router.post("/api/network/inventory/discover")
async def discover(request: Request) -> dict[str, Any]:
    _need_db()
    start = time.perf_counter()
    result = await _source(discovery.run("manual"))
    _audit(request, "network_discover", trigger="manual", devices=result["devices"], created=result["created"],
           by_vendor=result["by_vendor"])
    result["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return result


@router.get("/api/network/inventory/discover/status")
async def discover_status() -> dict[str, Any]:
    """Last discovery run (manual or hourly) and when the next scheduled one is due."""
    if not db.enabled():
        return {"interval_seconds": discovery.interval_seconds(), "last": None, "next_at": None}
    return await asyncio.to_thread(discovery.status)


@router.post("/api/network/inventory/import")
async def import_csv(request: Request) -> dict[str, Any]:
    """Body: the CSV itself (text/csv) — same columns as export."""
    _need_db()
    raw = await request.body()
    if len(raw) > CSV_MAX_BYTES:
        raise ApiError("network_bad_input", 400, reason=f"CSV larger than {CSV_MAX_BYTES} bytes")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError("network_bad_input", 400, reason="CSV must be UTF-8") from None
    rows, errors = store.parse_csv(text)
    bad_roles = [r["hostname"] for r in rows if r.get("role") and r["role"] not in vendors.ROLES]
    if bad_roles:
        errors.append(f"unknown role on: {', '.join(bad_roles[:10])}")
        rows = [r for r in rows if r["hostname"] not in bad_roles]
    counts = await asyncio.to_thread(store.import_rows, rows)
    _audit(request, "network_inventory_import", rows=len(rows), errors=len(errors), **counts)
    return {**counts, "errors": errors}


@router.get("/api/network/inventory/export.csv")
async def export_csv() -> Response:
    _need_db()
    text = await asyncio.to_thread(store.export_csv)
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="inventory.csv"'})


@router.get("/api/network/inventory/vendors")
async def list_vendors() -> dict[str, Any]:
    return {"vendors": [{"id": v["id"], "name_zh": v.get("name_zh"), "name_en": v.get("name_en"),
                         "tier": v.get("tier")} for v in vendors.vendors()],
            "roles": list(vendors.ROLES)}


@router.get("/api/network/inventory/capacities")
async def list_capacities() -> dict[str, Any]:
    _need_db()
    return {"capacities": await asyncio.to_thread(store.list_capacities)}


@router.put("/api/network/inventory/capacities")
async def set_capacity(body: CapacityBody, request: Request) -> dict[str, Any]:
    _need_db()
    await asyncio.to_thread(store.set_capacity, body.model, body.max_sessions)
    _audit(request, "network_capacity_set", model=body.model, max_sessions=body.max_sessions)
    return {"ok": True}


@router.delete("/api/network/inventory/capacities/{model}")
async def delete_capacity(model: str, request: Request) -> dict[str, Any]:
    _need_db()
    ok = await asyncio.to_thread(store.delete_capacity, model)
    if ok:
        _audit(request, "network_capacity_delete", model=model)
    return {"ok": ok}


@router.get("/api/network/devices/{instance}/context")
async def device_context(instance: str) -> dict[str, Any]:
    return {"instance": instance, "context": await context.device_context(instance)}


# ───────────────────────────── Prometheus scrape ─────────────────────────────


@router.get("/metrics/inventory")
async def metrics_inventory(request: Request) -> PlainTextResponse:
    from ..main import _metrics_scrape_allowed  # lazy: main imports this module

    if not _metrics_scrape_allowed(request):
        raise ApiError("metrics_token_required", 401,
                       headers={"WWW-Authenticate": 'Bearer realm="rst-metrics"'})
    if not db.enabled():
        return PlainTextResponse("", media_type="text/plain; version=0.0.4")
    caps, pols, ha = await asyncio.gather(
        asyncio.to_thread(store.device_capacities),
        asyncio.to_thread(store.interface_policies),
        asyncio.to_thread(store.ha_flags),
    )
    return PlainTextResponse(export.render(caps, pols, ha), media_type="text/plain; version=0.0.4")


# ───────────────────────────── views ─────────────────────────────


@router.get("/api/network/posture")
async def get_posture(hours: int = 24) -> dict[str, Any]:
    if not 1 <= hours <= 24 * 90:
        raise ApiError("invalid_request", reason="hours must be 1..2160")
    return await posture.overview(hours)


@router.get("/api/network/coverage")
async def get_coverage() -> dict[str, Any]:
    _need_db()
    return await coverage.run()


@router.get("/api/network/capacity")
async def get_capacity(window: str = "6h", horizon_days: float = 30) -> dict[str, Any]:
    feature_unlock.require(editions.CAPACITY_FORECAST)
    if window not in capacity.WINDOWS:
        raise ApiError("network_bad_input", 400, reason=f"window must be one of {', '.join(capacity.WINDOWS)}")
    if not 0 < horizon_days <= 365:
        raise ApiError("network_bad_input", 400, reason="horizon_days must be in (0, 365]")
    return await capacity.run(window, horizon_days)


@router.get("/api/network/capacity/history")
async def get_capacity_history(kind: str, instance: str, direction: str = "out", if_index: str = "",
                               window: str = "6h") -> dict[str, Any]:
    feature_unlock.require(editions.CAPACITY_FORECAST)
    if kind not in capacity.THRESHOLDS:
        raise ApiError("network_bad_input", 400, reason=f"kind must be one of {', '.join(capacity.THRESHOLDS)}")
    return await _source(capacity.history(kind, instance, direction, if_index, window))


@router.get("/api/network/noise")
async def get_noise(window: str = noise.DEFAULT_FLAP_WINDOW, instance: str | None = None) -> dict[str, Any]:
    return await noise.run(window, instance)
