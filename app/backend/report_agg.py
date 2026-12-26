# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network-operations report aggregations, one async function per section.

Every section reads Prometheus / Alertmanager through the shared clients (or
the analysis archive in PostgreSQL) and degrades on its own: a failed fetch
returns the empty shape with ``degraded`` set to a reason string. A report that
prints "no alerts" because Prometheus timed out is worse than no report — the
operator reads a broken pipeline as a quiet night.

All PromQL is evaluated at the window end with the window length as the range,
so a backfilled report (scheduler catch-up) covers its own historical window.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from . import alertmanager_client, db, editions, feature_unlock, output_lang, prom_client

logger = logging.getLogger("rst.report_agg")

# Per-source wall-clock budget, so a dead Prometheus degrades the report fast
# instead of stalling the request on retries.
SOURCE_TIMEOUT_S = float(os.getenv("RST_REPORT_SOURCE_TIMEOUT_S", "20"))
TOP_N = 10

#: Report section → the name an operator sees (zh, en). Also fixes banner order.
SOURCE_LABELS = {
    "alerts": ("告警概况", "Alert overview"),
    "links": ("链路利用率", "Link utilization"),
    "errors": ("错包/丢包", "Errors / discards"),
    "availability": ("设备可用率", "Device availability"),
    "capacity": ("容量风险", "Capacity risk"),
    "findings": ("AI 调查结论", "AI findings"),
}

# ── PromQL building blocks (metric names: lab/README.md, IF-MIB / blackbox) ──

_UTIL_IN = 'rate(ifHCInOctets[5m]) * 8 / (ifHighSpeed * 1e6 > 0)'
_UTIL_OUT = 'rate(ifHCOutOctets[5m]) * 8 / (ifHighSpeed * 1e6 > 0)'
#: Per-interface utilization (0..1), the busier direction.
#: clamp_max: a counter reset or a wrong ifHighSpeed reads as 170%; cap at 100%.
UTIL = (f'clamp_max(max by (instance, ifName, ifAlias) (label_replace({_UTIL_IN}, "dir", "in", "", "")'
        f' or label_replace({_UTIL_OUT}, "dir", "out", "", "")), 1)')
_SNMP_UP = 'up{job=~"snmp.*"}'
_ICMP_OK = 'probe_success{job=~".*icmp.*"}'
# D37: the paid capacity forecast looks further ahead the longer the report:
# daily 7 d, weekly 30 d, monthly 90 d. A custom range takes the tier whose
# period is nearest its length on a log scale (4 days reads as weekly, 2 as daily).
CAPACITY_HORIZONS = ((1, 7), (7, 30), (30, 90))  # (report period days, horizon days)


def capacity_horizon_days(start: datetime, end: datetime) -> int:
    span = max((end - start).total_seconds() / 86400, 1e-6)
    return min(CAPACITY_HORIZONS, key=lambda t: abs(math.log(span / t[0])))[1]


def collect_degraded(ctx: dict) -> list[dict]:
    """The sections in ``ctx`` whose numbers are placeholders from a failed
    fetch. Shared by the API payload and the markdown so they cannot disagree."""
    return [
        {"source": name, "label": output_lang.t(*label), "reason": (ctx.get(name) or {}).get("degraded")}
        for name, label in SOURCE_LABELS.items()
        if (ctx.get(name) or {}).get("degraded")
    ]


def _reason(e: BaseException) -> str:
    """Short, renderable failure reason. asyncio.TimeoutError stringifies to ""."""
    return (str(e) or type(e).__name__)[:160]


def _dur(seconds: float) -> str:
    return f"{max(60, int(seconds))}s"


def step_for(seconds: float) -> int:
    """Subquery / range step: ~300 points at most, never under 5 minutes."""
    return max(300, int(seconds // 288 // 60 * 60) or 300)


async def _q(expr: str, at: datetime) -> list[dict[str, Any]]:
    data = await asyncio.wait_for(prom_client.query(expr, at.timestamp()), SOURCE_TIMEOUT_S)
    return (data or {}).get("result") or []


def _val(sample: dict) -> float:
    try:
        return float(sample["value"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return 0.0


def _iface(m: dict) -> dict[str, str]:
    return {"instance": m.get("instance", ""), "ifName": m.get("ifName", ""), "ifAlias": m.get("ifAlias", "")}


async def _guard(name: str, empty: dict, fn: Callable[[], Awaitable[dict]]) -> dict:
    try:
        return {**await fn(), "degraded": None}
    except Exception as e:  # noqa: BLE001 — a section never breaks the report
        logger.warning("report_section_failed", extra={"section": name, "error": _reason(e)})
        return {**empty, "degraded": _reason(e)}


# ───────────────────────────── sections ─────────────────────────────

_SEVERITIES = ("critical", "warning")  # D4: two levels only


def _sev(s: str | None) -> str:
    return s if s in _SEVERITIES else "warning"


async def alerts_overview(start: datetime, end: datetime) -> dict:
    """Alerts that fired in the window (distinct alert series from Prometheus'
    ALERTS), the firing curve, and what is still firing now (Alertmanager)."""
    empty = {"total": 0, "severity": {s: 0 for s in _SEVERITIES}, "top_alerts": [],
             "top_devices": [], "timeline": [], "firing_now": None}

    async def run() -> dict:
        w = _dur((end - start).total_seconds())
        fired = await _q(f'count by (alertname, severity) (max_over_time(ALERTS{{alertstate="firing"}}[{w}]))', end)
        devices = await _q(
            f'topk({TOP_N}, count by (instance) (max_over_time(ALERTS{{alertstate="firing", instance!=""}}[{w}])))', end)
        step = step_for((end - start).total_seconds())
        rng = await asyncio.wait_for(prom_client.query_range(
            'count(ALERTS{alertstate="firing"}) or vector(0)', start.timestamp(), end.timestamp(), step),
            SOURCE_TIMEOUT_S)
        series = ((rng or {}).get("result") or [{}])[0].get("values") or []

        sev = {s: 0 for s in _SEVERITIES}
        by_name: dict[str, dict] = {}
        for r in fired:
            m, n = r.get("metric") or {}, int(_val(r))
            s = _sev(m.get("severity"))
            sev[s] += n
            row = by_name.setdefault(m.get("alertname", "?"), {"alertname": m.get("alertname", "?"),
                                                                "count": 0, "severity": s})
            row["count"] += n
            if s == "critical":
                row["severity"] = "critical"
        top = sorted(by_name.values(), key=lambda r: (-r["count"], r["alertname"]))[:TOP_N]

        firing_now: dict | None
        try:
            active = await asyncio.wait_for(
                alertmanager_client.alerts(active=True, silenced=False, inhibited=False), SOURCE_TIMEOUT_S)
            firing_now = {s: 0 for s in _SEVERITIES}
            for a in active:
                firing_now[_sev((a.get("labels") or {}).get("severity"))] += 1
        except Exception as e:  # noqa: BLE001 — Prometheus half is still real
            logger.info("report_alertmanager_unavailable", extra={"error": _reason(e)})
            firing_now = None
        return {
            "total": sum(sev.values()), "severity": sev, "top_alerts": top,
            "top_devices": [{"instance": (r.get("metric") or {}).get("instance", ""), "count": int(_val(r))}
                            for r in devices],
            "timeline": [{"ts": float(t), "count": int(float(v))} for t, v in series],
            "firing_now": firing_now,
        }

    return await _guard("alerts", empty, run)


async def top_links(start: datetime, end: datetime) -> dict:
    """Busiest interfaces: peak and average utilization over the window."""
    empty = {"links": []}

    async def run() -> dict:
        span = (end - start).total_seconds()
        w, step = _dur(span), step_for(span)
        peak = await _q(f'topk({TOP_N}, max_over_time(({UTIL})[{w}:{step}s]))', end)
        avg = await _q(f'avg_over_time(({UTIL})[{w}:{step}s])', end)
        avg_by = {tuple(_iface(r.get("metric") or {}).values()): _val(r) for r in avg}
        links = []
        for r in sorted(peak, key=_val, reverse=True):
            key = _iface(r.get("metric") or {})
            links.append({**key, "peak": round(_val(r), 4), "avg": round(avg_by.get(tuple(key.values()), 0.0), 4)})
        return {"links": links}

    return await _guard("links", empty, run)


async def interface_errors(start: datetime, end: datetime) -> dict:
    """Interfaces with the most error / discarded packets in the window."""
    empty = {"errors": [], "discards": []}

    async def run() -> dict:
        w = _dur((end - start).total_seconds())

        async def top(a: str, b: str) -> list[dict]:
            rows = await _q(f'topk({TOP_N}, sum by (instance, ifName, ifAlias)'
                            f' (increase({a}[{w}]) + increase({b}[{w}])) > 0)', end)
            return [{**_iface(r.get("metric") or {}), "count": int(round(_val(r)))}
                    for r in sorted(rows, key=_val, reverse=True)]

        errors, discards = await asyncio.gather(top("ifInErrors", "ifOutErrors"),
                                                top("ifInDiscards", "ifOutDiscards"))
        return {"errors": errors, "discards": discards}

    return await _guard("errors", empty, run)


async def device_availability(start: datetime, end: datetime) -> dict:
    """Per-device ICMP reachability and SNMP collection success over the window."""
    empty = {"devices": 0, "avg_reachability": None, "avg_snmp": None, "worst": []}

    async def run() -> dict:
        w = _dur((end - start).total_seconds())
        icmp, snmp = await asyncio.gather(
            _q(f'avg by (instance) (avg_over_time({_ICMP_OK}[{w}]))', end),
            _q(f'avg by (instance) (avg_over_time({_SNMP_UP}[{w}]))', end))
        rows: dict[str, dict] = {}
        for name, res in (("reachability", icmp), ("snmp", snmp)):
            for r in res:
                inst = (r.get("metric") or {}).get("instance", "")
                rows.setdefault(inst, {"instance": inst, "reachability": None, "snmp": None})[name] = round(_val(r), 4)

        def avg(k: str) -> float | None:
            vals = [r[k] for r in rows.values() if r[k] is not None]
            return round(sum(vals) / len(vals), 4) if vals else None

        def worst_of(r: dict) -> float:
            return min(v for v in (r["reachability"], r["snmp"], 1.0) if v is not None)

        worst = sorted((r for r in rows.values() if worst_of(r) < 1.0), key=worst_of)[:TOP_N]
        return {"devices": len(rows), "avg_reachability": avg("reachability"),
                "avg_snmp": avg("snmp"), "worst": worst}

    return await _guard("availability", empty, run)


# ── capacity (D30 / D31): the forecast is Enterprise (capacity_forecast) and lives in
# ee/capacity.py, registered here as a provider. Without the license the
# section is the current utilization ranking only — no extrapolation. ──

CapacityProvider = Callable[[datetime, datetime], Awaitable[dict]]
_capacity_provider: CapacityProvider | None = None
_FW_USAGE = 'network:firewall_sessions:current / on(instance) network:firewall_session_capacity:max'


def register_capacity_provider(fn: CapacityProvider | None) -> None:
    """``fn(start, end)`` fits over the report window, evaluated at ``end``, and
    returns ``{"method": "forecast", "links": [...], "firewalls": [...], "devices": [...]}``."""
    global _capacity_provider
    _capacity_provider = fn


async def utilization_ranking(end: datetime) -> dict:
    """Busiest links and firewall session tables at ``end`` (free)."""
    links, fw = await asyncio.gather(_q(f'topk({TOP_N}, {UTIL})', end), _q(f'topk({TOP_N}, {_FW_USAGE})', end))
    return {
        "links": [{**_iface(r.get("metric") or {}), "current": round(_val(r), 4)}
                  for r in sorted(links, key=_val, reverse=True)],
        "firewalls": [{"instance": (r.get("metric") or {}).get("instance", ""), "current": round(_val(r), 4)}
                      for r in sorted(fw, key=_val, reverse=True)],
    }


async def capacity_risk(start: datetime, end: datetime) -> dict:
    entitled = feature_unlock.entitled(editions.CAPACITY_FORECAST)
    use = entitled and _capacity_provider is not None
    empty = {"method": "", "horizon_days": capacity_horizon_days(start, end), "fit_window_days": None,
             "links": [], "firewalls": [], "devices": [], "needs_license": not entitled}

    async def run() -> dict:
        if use:
            res = await asyncio.wait_for(_capacity_provider(start, end), SOURCE_TIMEOUT_S * 2)
        else:
            res = {"method": "utilization", **await utilization_ranking(end)}
        return {**empty, **res}

    return await _guard("capacity", empty, run)


async def ai_findings(start: datetime, end: datetime) -> dict:
    """What the Copilot concluded in the window: investigations and triage runs
    from the analysis archive (PostgreSQL)."""
    empty = {"total": 0, "by_kind": {}, "items": []}
    if not db.enabled():
        return {**empty, "degraded": None}

    async def run() -> dict:
        lo, hi = start.timestamp(), end.timestamp()
        kinds = await db.arows(
            "SELECT kind, count(*) AS n FROM rst_analysis WHERE created_at >= %s AND created_at < %s"
            " GROUP BY kind", (lo, hi))
        items = await db.arows(
            "SELECT kind, created_at, title, summary, severity FROM rst_analysis"
            " WHERE created_at >= %s AND created_at < %s AND kind IN ('investigation', 'triage')"
            " ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'warning' THEN 1"
            " ELSE 2 END, created_at DESC LIMIT %s", (lo, hi, TOP_N))
        by_kind = {r["kind"]: int(r["n"]) for r in kinds}
        return {"total": sum(by_kind.values()), "by_kind": by_kind,
                "items": [{"kind": r["kind"], "created_at": r["created_at"], "title": r["title"] or "",
                           "summary": r["summary"] or "", "severity": r["severity"] or ""} for r in items]}

    return await _guard("findings", empty, run)
