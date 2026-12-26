# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Auto-discovery: snmp targets in Prometheus → inventory rows.

A device is every `instance` of `up{job=~"snmp.*"}`. Identity comes from the
SNMP system group snmp_exporter exposes as info metrics (`sysObjectID`,
`sysDescr`, `sysName`, `sysLocation`, value 1, reading in the same-named
label). Vendor is always decided by sysObjectID (target labels are not trusted
for that — they are what this is supposed to check); model / role / site take
the target label when the scrape config has one, else a guess.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections import Counter
from datetime import timedelta
from typing import Any

from .. import audit, audit_actions, db, prom_client
from . import store, vendors

SNMP_JOB = 'job=~"snmp.*"'


async def _vector(expr: str) -> list[dict[str, Any]]:
    data = await prom_client.query(expr)
    return (data.get("result") or []) if isinstance(data, dict) else []


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build_devices(up: list[dict[str, Any]], system: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pure: Prometheus vectors → device dicts (see module docstring)."""
    targets: dict[str, dict[str, str]] = {}
    for s in up:
        m = s.get("metric") or {}
        if m.get("instance"):
            targets.setdefault(m["instance"], {}).update(m)
    sysvals: dict[str, dict[str, str]] = {}
    for s in system:
        m = s.get("metric") or {}
        name, inst = m.get("__name__"), m.get("instance")
        if inst and name:
            sysvals.setdefault(inst, {})[name] = m.get(name, "")
            targets.setdefault(inst, {k: v for k, v in m.items() if k in ("site", "role", "model")})

    out = []
    for inst in sorted(targets):
        labels, sv = targets[inst], sysvals.get(inst, {})
        oid = sv.get("sysObjectID", "")
        vendor = vendors.identify_vendor(oid)["id"] if oid else ""
        model = labels.get("model") or vendors.guess_model(sv.get("sysDescr"))
        role = labels.get("role") or vendors.guess_role(sv.get("sysName") or inst, vendor)
        out.append({
            "instance": inst,
            "hostname": sv.get("sysName", ""),
            "vendor": vendor,
            "model": model,
            "role": role if role in vendors.ROLES else "",
            "site": labels.get("site") or vendors.guess_site(sv.get("sysLocation")),
            "sys_object_id": oid,
            "sys_descr": (sv.get("sysDescr") or "")[:1000],
            "label_vendor": labels.get("vendor", ""),  # for the report only
        })
    return out


def build_interfaces(oper: list, admin: list, speed: list) -> dict[str, list[dict[str, Any]]]:
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for key, vec in (("oper_status", oper), ("admin_status", admin), ("speed_mbps", speed)):
        for s in vec:
            m = s.get("metric") or {}
            inst, idx = m.get("instance"), m.get("ifIndex")
            if not inst or idx is None:
                continue
            r = rows.setdefault((inst, str(idx)), {
                "if_index": str(idx), "if_name": m.get("ifName") or m.get("ifDescr") or "",
                "if_alias": m.get("ifAlias", ""),
            })
            v = _num((s.get("value") or [None, None])[1])
            r[key] = v if key == "speed_mbps" else (int(v) if v is not None else None)
    out: dict[str, list[dict[str, Any]]] = {}
    for (inst, _), r in rows.items():
        out.setdefault(inst, []).append(r)
    return out


def summarize(devices: list[dict[str, Any]]) -> dict[str, Any]:
    by_vendor = Counter(d["vendor"] or "unidentified" for d in devices)
    mismatched = [
        {"instance": d["instance"], "identified": d["vendor"], "label": d["label_vendor"]}
        for d in devices if d["vendor"] and d["label_vendor"] and d["vendor"] != d["label_vendor"]
    ]
    return {
        "devices": len(devices),
        "by_vendor": dict(sorted(by_vendor.items())),
        "no_sysobjectid": sorted(d["instance"] for d in devices if not d["sys_object_id"]),
        "label_mismatch": mismatched,
    }


SYS_METRICS = ("sysObjectID", "sysDescr", "sysName", "sysLocation")


async def _system() -> list[dict[str, Any]]:
    """last_over_time: a device whose SNMP is down right now is still identified
    from what it answered earlier today. (It drops __name__, so put it back.)"""
    vecs = await asyncio.gather(*(_vector(f"last_over_time({n}{{{SNMP_JOB}}}[1d])") for n in SYS_METRICS))
    out = []
    for name, vec in zip(SYS_METRICS, vecs):
        for s in vec:
            out.append({**s, "metric": {**(s.get("metric") or {}), "__name__": name}})
    return out


async def discover() -> dict[str, Any]:
    up, system, oper, admin, speed = await asyncio.gather(
        _vector(f"up{{{SNMP_JOB}}}"),
        _system(),
        _vector(f"ifOperStatus{{{SNMP_JOB}}}"),
        _vector(f"ifAdminStatus{{{SNMP_JOB}}}"),
        _vector(f"ifHighSpeed{{{SNMP_JOB}}}"),
    )
    devices = build_devices(up, system)
    interfaces = build_interfaces(oper, admin, speed)
    counts = await asyncio.to_thread(store.upsert_discovered, devices)
    known = {d["instance"] for d in devices}
    n_if = 0
    for inst, ifs in interfaces.items():
        if inst in known:
            n_if += await asyncio.to_thread(store.replace_interfaces, inst, ifs)
    return {**summarize(devices), **counts, "interfaces": n_if}


# ───────────────────────── scheduled run (D14) ─────────────────────────
# RST_DISCOVERY_INTERVAL_SECONDS: default 3600, 0 = off, minimum 300.
# One row (net_discovery_state) records the last run, manual or scheduled; a
# replica runs the scheduled one only after winning the conditional UPDATE on
# started_at, so several workers / replicas run it once per interval. A run
# that crashed mid-way simply gets retried after the next interval. A run that
# finished empty or failed (fresh install: Prometheus has no data yet) is
# retried after RETRY_SECONDS instead of waiting the full interval.

logger = logging.getLogger("rst.network.discovery")
TICK_SECONDS = 60.0
RETRY_SECONDS = 300
_EMPTY_OR_FAILED = "(finished_at IS NOT NULL AND (ok IS NOT TRUE OR (result->>'devices')::int = 0))"
_task: asyncio.Task | None = None


def interval_seconds() -> int:
    raw = os.environ.get("RST_DISCOVERY_INTERVAL_SECONDS", "").strip()
    try:
        v = int(raw) if raw else 3600
    except ValueError:
        return 3600
    return 0 if v <= 0 else max(v, 300)


def _claim(trigger: str, every: int) -> bool:
    """Scheduled: only if the last start is older than ``every``. Manual: always."""
    cond = "" if trigger == "manual" else \
        (" AND (started_at IS NULL OR started_at < now() - make_interval(secs => %s)"
         f" OR ({_EMPTY_OR_FAILED} AND started_at < now() - make_interval(secs => %s)))")
    params: tuple = (trigger,) if trigger == "manual" else (trigger, every, min(every, RETRY_SECONDS))
    return db.rowcount(
        "UPDATE net_discovery_state SET started_at = now(), finished_at = NULL, trigger = %s,"
        " ok = NULL, error = '' WHERE id = 1" + cond, params) == 1


def _finish(result: dict[str, Any] | None, error: str = "") -> None:
    db.run("UPDATE net_discovery_state SET finished_at = now(), ok = %s, result = %s, error = %s WHERE id = 1",
           (result is not None, db.Json(result) if result is not None else None, error[:1000]))


async def run(trigger: str) -> dict[str, Any] | None:
    """discover() with its outcome recorded. Returns None when a scheduled run
    lost the claim to another replica. Errors are recorded, then re-raised."""
    if not await asyncio.to_thread(_claim, trigger, interval_seconds()):
        return None
    try:
        result = await discover()
    except Exception as e:  # noqa: BLE001 — recorded for the page, then surfaced
        await asyncio.to_thread(_finish, None, str(e) or type(e).__name__)
        raise
    await asyncio.to_thread(_finish, result)
    return result


def status() -> dict[str, Any]:
    every = interval_seconds()
    row = (db.rows("SELECT started_at, finished_at, trigger, ok, result, error,"
                   f" {_EMPTY_OR_FAILED} AS retry FROM net_discovery_state WHERE id = 1") or [{}])[0]
    started = row.get("started_at")
    wait = min(every, RETRY_SECONDS) if row.pop("retry", False) else every
    return {
        "interval_seconds": every,
        "last": row if started else None,
        "next_at": (started + timedelta(seconds=wait)) if (every and started) else None,
    }


async def _loop() -> None:
    while True:
        try:
            if db.enabled() and interval_seconds():
                result = await run("scheduled")
                if result is not None:
                    logger.info("discovery_scheduled_done", extra={"devices": result["devices"],
                                                                   # not "created": LogRecord owns it
                                                                   "devices_created": result["created"]})
                    await audit.write_event(audit_actions.NETWORK_DISCOVER, extra={"trigger": "scheduled", "devices": result["devices"],
                                                   "created": result["created"]})
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001 — Prometheus/DB down: recorded, try next interval
            logger.warning("discovery_scheduled_failed", exc_info=True)
        await asyncio.sleep(TICK_SECONDS)


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
