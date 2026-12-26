# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network posture overview (decision 2c). Every section is computed on its own
and degrades to `{"error": ...}` alone — one failed query must not blank the page.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from .. import alertmanager_client, prom_client
from ..alerts import metrics as alert_metrics

log = logging.getLogger(__name__)

SNMP = 'job=~"snmp.*"'
ICMP = 'job=~"blackbox.*icmp.*"'
TOP_N = 10

# Interfaces that count as "links": described (D1 default) and admin up.
LINK_STATUS = (f'ifOperStatus{{{SNMP},ifAlias!=""}} '
               f'and on(instance, ifIndex) ifAdminStatus{{{SNMP}}} == 1')


def _util(direction: str) -> str:
    counter = "ifHCInOctets" if direction == "in" else "ifHCOutOctets"
    return (f'label_replace(rate({counter}{{{SNMP}}}[5m]) * 8 / (ifHighSpeed{{{SNMP}}} * 1e6 > 0), '
            f'"direction", "{direction}", "", "")')


UTIL_TOP = f"topk({TOP_N}, {_util('in')} or {_util('out')})"


def _ratio_top(kind: str) -> str:
    return (f"topk({TOP_N}, (rate(ifIn{kind}{{{SNMP}}}[5m]) + rate(ifOut{kind}{{{SNMP}}}[5m])) "
            f"/ ((rate(ifHCInUcastPkts{{{SNMP}}}[5m]) + rate(ifHCOutUcastPkts{{{SNMP}}}[5m])) > 0) > 0)")


ERRORS_TOP = _ratio_top("Errors")
DISCARDS_TOP = _ratio_top("Discards")


async def _vec(expr: str) -> list[dict[str, Any]]:
    data = await prom_client.query(expr)
    return (data or {}).get("result") or []


def _val(s: dict[str, Any]) -> float:
    try:
        return float(s["value"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return 0.0


def _iface(s: dict[str, Any]) -> dict[str, Any]:
    m = s.get("metric") or {}
    return {"instance": m.get("instance", ""), "ifName": m.get("ifName", ""),
            "ifAlias": m.get("ifAlias", ""), "direction": m.get("direction"),
            "value": _val(s)}


def availability(vec: list[dict[str, Any]]) -> dict[str, Any]:
    down = sorted({(s.get("metric") or {}).get("instance", "") for s in vec if _val(s) != 1})
    total = len({(s.get("metric") or {}).get("instance") for s in vec})
    return {"total": total, "up": total - len(down), "down": down,
            "ratio": (total - len(down)) / total if total else None}


def links(vec: list[dict[str, Any]]) -> dict[str, Any]:
    down = [_iface(s) for s in vec if _val(s) != 1]
    return {"total": len(vec), "up": len(vec) - len(down),
            "down": sorted(down, key=lambda i: (i["instance"], i["ifName"]))}


def alert_counts(alerts: list[dict[str, Any]]) -> dict[str, Any]:
    firing = [a for a in alerts if ((a.get("status") or {}).get("state") or "active") == "active"]
    sev = Counter((a.get("labels") or {}).get("severity", "") for a in firing)
    return {
        "total": len(firing),
        "critical": sev.get("critical", 0),
        "warning": sev.get("warning", 0),
        "other": len(firing) - sev.get("critical", 0) - sev.get("warning", 0),
        "by_alertname": Counter((a.get("labels") or {}).get("alertname", "") for a in firing).most_common(10),
    }


async def _section(coro, shape):
    try:
        return shape(await coro)
    except prom_client.SourceError as e:
        return {"error": str(e)}


def mtt(hours: int) -> dict[str, Any]:
    """MTTA / MTTR for alerts that started in the last `hours`, overall and by
    severity (alerts.metrics; sync — call via to_thread)."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    try:
        overall = alert_metrics.mtta_mttr(since, None)
        by_sev = alert_metrics.mtta_mttr(since, None, by="severity")["groups"]
    except Exception as e:  # DB down must not blank the page — same contract as _section
        log.warning("posture mtt failed: %s", e)
        return {"error": str(e)}
    return {"window_hours": hours, **overall, "by_severity": by_sev}


async def overview(hours: int = 24) -> dict[str, Any]:
    icmp, snmp, link, util, err, disc, al, mt = await asyncio.gather(
        _section(_vec(f"probe_success{{{ICMP}}}"), availability),
        _section(_vec(f"up{{{SNMP}}}"), availability),
        _section(_vec(LINK_STATUS), links),
        _section(_vec(UTIL_TOP), lambda v: [_iface(s) for s in v]),
        _section(_vec(ERRORS_TOP), lambda v: [_iface(s) for s in v]),
        _section(_vec(DISCARDS_TOP), lambda v: [_iface(s) for s in v]),
        _section(alertmanager_client.alerts(active=True, silenced=False, inhibited=False), alert_counts),
        asyncio.to_thread(mtt, hours),
    )
    return {
        "reachability": {"icmp": icmp, "snmp": snmp},
        "links": link,
        "utilization_top": util,
        "errors_top": err,
        "discards_top": disc,
        "alerts": al,
        "mtt": mt,
    }
