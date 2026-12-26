# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert noise reduction: flapping interfaces, duplicate-alert merge hints,
inhibition-rule suggestions. Read-only — every suggestion is a snippet the
operator pastes into Alertmanager / applies through the rule flow.

Served at GET /api/network/noise for the triage page (alerts stream).
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from typing import Any

import yaml

from .. import alertmanager_client, prom_client
from . import store

SNMP = 'job=~"snmp.*"'
FLAP_WINDOWS = {"10m": 600, "30m": 1800, "1h": 3600}
DEFAULT_FLAP_WINDOW = "10m"
FLAP_MIN_CHANGES = 3  # same as the rule pack's NetworkInterfaceFlapping


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"')


def flap_expr(window: str, instance: str | None = None) -> str:
    sel = SNMP + (f',instance="{_esc(instance)}"' if instance else "")
    return f"changes(ifOperStatus{{{sel}}}[{window}]) >= {FLAP_MIN_CHANGES}"


def flapping_items(vec: list, policies: dict[tuple[str, str], str]) -> list[dict[str, Any]]:
    out = []
    for s in vec:
        m = s.get("metric") or {}
        key = (m.get("instance", ""), m.get("ifIndex", ""))
        out.append({
            "instance": key[0], "ifIndex": key[1], "ifName": m.get("ifName", ""),
            "ifAlias": m.get("ifAlias", ""), "changes": int(float(s["value"][1])),
            "policy": policies.get(key, "default"),
        })
    return sorted(out, key=lambda i: -i["changes"])


def pair_links(items: list[dict[str, Any]], lldp: list) -> list[dict[str, Any]]:
    """Tag both ends of one physical link with the same `link` id (from LLDP),
    so a flapping link reads as one problem, not two."""
    peer: dict[tuple[str, str], str] = {}
    for s in lldp:
        m = s.get("metric") or {}
        peer[(m.get("instance", ""), m.get("lldpRemLocalPortNum", ""))] = m.get("lldpRemSysName", "")
    for i in items:
        p = peer.get((i["instance"], i["ifIndex"]), "")
        i["peer"] = p
        i["link"] = " - ".join(sorted([i["instance"], p])) if p else f'{i["instance"]}:{i["ifName"]}'
    return items


def duplicates(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Firing alerts that are the same thing more than once.

    - same alertname + instance, several series (one per interface/sensor):
      group them in one notification → group_by [alertname, instance]
    - same alertname on 3+ devices at once: likely one upstream cause →
      group_by [alertname] and check the common upstream first
    """
    by_inst: dict[tuple[str, str], list] = defaultdict(list)
    by_name: dict[str, set] = defaultdict(set)
    for a in alerts:
        lb = a.get("labels") or {}
        name, inst = lb.get("alertname", ""), lb.get("instance", "")
        by_inst[(name, inst)].append(a.get("fingerprint", ""))
        by_name[name].add(inst)
    out = [{"kind": "same_device", "alertname": n, "instance": i, "count": len(fps),
            "group_by": ["alertname", "instance"]}
           for (n, i), fps in by_inst.items() if len(fps) > 1]
    out += [{"kind": "many_devices", "alertname": n, "instances": sorted(insts), "count": len(insts),
             "group_by": ["alertname"]}
            for n, insts in by_name.items() if len(insts) >= 3]
    return sorted(out, key=lambda d: -d["count"])


# Candidate inhibitions: when `source` fires for a device/interface, `target`
# alerts on the same `equal` labels are symptoms, not news.
INHIBIT_CANDIDATES = [
    {"id": "unreachable_mutes_device",
     "source_matchers": ['alertname="NetworkDeviceUnreachable"'],
     "target_matchers": ['alertname=~"Network.*|Snmp.*"', 'alertname!="NetworkDeviceUnreachable"'],
     "equal": ["instance"]},
    {"id": "snmp_failed_mutes_snmp_symptoms",
     "source_matchers": ['alertname="SnmpScrapeFailed"'],
     "target_matchers": ['alertname="SnmpScrapeSlow"'],
     "equal": ["instance"]},
    {"id": "down_mutes_interface_symptoms",
     "source_matchers": ['alertname="NetworkInterfaceDown"'],
     "target_matchers": ['alertname=~"NetworkInterface(Flapping|ErrorRateHigh|DiscardRateHigh)"'],
     "equal": ["instance", "ifIndex"]},
]


def _match(lb: dict[str, str], matchers: list[str]) -> bool:
    for m in matchers:
        mm = re.match(r'(\w+)\s*(=~|!=|=)\s*"(.*)"$', m)
        if not mm:
            return False
        k, op, v = mm.groups()
        val = lb.get(k, "")
        ok = (val == v) if op == "=" else (val != v) if op == "!=" else bool(re.fullmatch(v, val))
        if not ok:
            return False
    return True


def _configured(am_config: dict, cand: dict) -> bool:
    for r in am_config.get("inhibit_rules") or []:
        src = r.get("source_matchers") or []
        if sorted(src) == sorted(cand["source_matchers"]) and set(r.get("equal") or []) == set(cand["equal"]):
            return True
    return False


def inhibit_suggestions(alerts: list[dict[str, Any]], am_config: dict) -> list[dict[str, Any]]:
    out = []
    for c in INHIBIT_CANDIDATES:
        sources = [a.get("labels") or {} for a in alerts if _match(a.get("labels") or {}, c["source_matchers"])]
        suppressed = 0
        for a in alerts:
            lb = a.get("labels") or {}
            if _match(lb, c["target_matchers"]) and any(
                    all(lb.get(e) == s.get(e) for e in c["equal"]) for s in sources):
                suppressed += 1
        snippet = yaml.safe_dump({"inhibit_rules": [{k: c[k] for k in ("source_matchers", "target_matchers", "equal")}]},
                                 sort_keys=False, allow_unicode=True)
        out.append({"id": c["id"], "configured": _configured(am_config, c),
                    "would_suppress_now": suppressed, "snippet": snippet})
    return out


async def run(window: str = DEFAULT_FLAP_WINDOW, instance: str | None = None) -> dict[str, Any]:
    win = window if window in FLAP_WINDOWS else DEFAULT_FLAP_WINDOW
    errors: dict[str, str] = {}

    async def _flaps():
        data = await prom_client.query(flap_expr(win, instance))
        return (data or {}).get("result") or []

    async def _lldp():
        data = await prom_client.query(f"last_over_time(lldpRemSysName{{{SNMP}}}[1h])")
        return (data or {}).get("result") or []

    flap_vec, lldp, alerts, status, ifaces = await asyncio.gather(
        _flaps(),
        _lldp(),
        alertmanager_client.alerts(active=True, silenced=False, inhibited=False),
        alertmanager_client.status(),
        asyncio.to_thread(store.interface_policies) if store.db.enabled() else asyncio.sleep(0, []),
        return_exceptions=True,
    )
    for name, v in (("flapping", flap_vec), ("alerts", alerts), ("alertmanager_status", status)):
        if isinstance(v, BaseException):
            errors[name] = str(v)
    policies = {} if isinstance(ifaces, BaseException) else {
        (p["instance"], p["if_index"]): p["policy"] for p in ifaces or []}
    alerts = [] if isinstance(alerts, BaseException) else alerts
    if instance:
        alerts = [a for a in alerts if (a.get("labels") or {}).get("instance") == instance]
    am_cfg: dict = {}
    if not isinstance(status, BaseException):
        try:
            am_cfg = yaml.safe_load(((status or {}).get("config") or {}).get("original") or "") or {}
        except yaml.YAMLError:
            am_cfg = {}
    return {
        "window": win,
        "flapping": [] if isinstance(flap_vec, BaseException) else pair_links(
            flapping_items(flap_vec, policies), [] if isinstance(lldp, BaseException) else lldp),
        "duplicates": duplicates(alerts),
        "inhibit_suggestions": inhibit_suggestions(alerts, am_cfg),
        "errors": errors,
    }
