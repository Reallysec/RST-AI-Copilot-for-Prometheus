# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-coverage baseline (decision 2b): is the network actually watched?

Checks, each `{id, verdict, count, items}` (verdict ok/warn/fail/unknown):
  not_collected        inventory devices with no snmp target (fail if the
                       inventory says it is monitored, warn if it says not)
  not_in_inventory     snmp targets the inventory does not know (run discovery)
  snmp_failures        up == 0, flaky over the last hour, or scrape > 8 s (D3)
  missing_description  admin-up interfaces with empty ifAlias (D1: not alerted)
  key_interface_rules  critical / described interfaces vs loaded alert rules
                       (down, utilization, errors)
  rule_quality         loaded alert rules without `for`, runbook, a D4 severity,
                       or with `$value` in a label (one series per value)
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from .. import prom_client
from . import store

SNMP = 'job=~"snmp.*"'
SLOW_SCRAPE_S = 8.0
ITEM_CAP = 200

OK, WARN, FAIL, UNKNOWN = "ok", "warn", "fail", "unknown"


def _check(id_: str, verdict: str, items: list, **extra: Any) -> dict[str, Any]:
    return {"id": id_, "verdict": verdict, "count": len(items), "items": items[:ITEM_CAP], **extra}


def _m(s: dict) -> dict:
    return s.get("metric") or {}


def _v(s: dict) -> float:
    try:
        return float(s["value"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return 0.0


def not_collected(devices: list[dict], targets: set[str]) -> dict[str, Any]:
    items = [{"instance": d["instance"], "monitored": d["monitored"], "vendor": d["vendor"],
              "model": d["model"], "site": d["site"], "owner": d["owner"]}
             for d in devices if d["instance"] not in targets]
    verdict = FAIL if any(i["monitored"] for i in items) else (WARN if items else OK)
    return _check("not_collected", verdict, items, devices=len(devices))


def not_in_inventory(devices: list[dict], targets: set[str]) -> dict[str, Any]:
    known = {d["instance"] for d in devices}
    items = [{"instance": t} for t in sorted(targets - known)]
    return _check("not_in_inventory", WARN if items else OK, items)


def snmp_failures(up: list, flaky: list, slow: list) -> dict[str, Any]:
    items: dict[str, dict[str, Any]] = {}
    for s in up:
        if _v(s) == 0:
            items[_m(s).get("instance", "")] = {"instance": _m(s).get("instance", ""), "kind": "down"}
    for s in flaky:
        inst = _m(s).get("instance", "")
        if inst not in items:
            items[inst] = {"instance": inst, "kind": "flaky", "fail_ratio": round(_v(s), 3)}
    for s in slow:
        inst = _m(s).get("instance", "")
        if inst not in items:
            items[inst] = {"instance": inst, "kind": "slow", "seconds": round(_v(s), 2)}
    out = sorted(items.values(), key=lambda i: (i["kind"] != "down", i["instance"]))
    verdict = FAIL if any(i["kind"] == "down" for i in out) else (WARN if out else OK)
    return _check("snmp_failures", verdict, out)


def missing_description(vec: list, ignored: set[tuple[str, str]]) -> dict[str, Any]:
    items = sorted(
        ({"instance": _m(s).get("instance", ""), "ifIndex": _m(s).get("ifIndex", ""),
          "ifName": _m(s).get("ifName", "")} for s in vec
         if (_m(s).get("instance"), _m(s).get("ifIndex")) not in ignored),
        key=lambda i: (i["instance"], i["ifName"]),
    )
    return _check("missing_description", WARN if items else OK, items)


# Which loaded alert rules cover which concern, by the metric they read.
_CATEGORIES = {
    "down": re.compile(r"\bifOperStatus\b"),
    "utilization": re.compile(r"\bif(HC)?(In|Out)Octets\b"),
    "errors": re.compile(r"\bif(In|Out)Errors\b"),
}


def alert_rules(rules_data: dict) -> list[dict[str, Any]]:
    return [r for g in (rules_data or {}).get("groups") or [] for r in g.get("rules") or []
            if r.get("type") == "alerting"]


def key_interface_rules(rules: list[dict], key_ifaces: list[dict]) -> dict[str, Any]:
    """key_ifaces: [{instance, ifIndex, ifName, ifAlias, policy}]. A described
    interface is covered by any rule of the category; an *undescribed* critical
    one only by a rule that reads rst_interface_policy (the D1 default filter
    `ifAlias!=""` skips it)."""
    by_cat: dict[str, list[str]] = {c: [] for c in _CATEGORIES}
    policy_aware: dict[str, bool] = {c: False for c in _CATEGORIES}
    for r in rules:
        q = r.get("query", "")
        for cat, pat in _CATEGORIES.items():
            if pat.search(q):
                by_cat[cat].append(r.get("name", ""))
                policy_aware[cat] |= "rst_interface_policy" in q
    items = []
    for cat in _CATEGORIES:
        for i in key_ifaces:
            uncovered = not by_cat[cat] or (cat == "down" and not i["ifAlias"] and not policy_aware[cat])
            if uncovered:
                items.append({**i, "category": cat})
    return _check("key_interface_rules", (FAIL if items else OK) if key_ifaces else OK, items,
                  rules_by_category={c: sorted(set(v)) for c, v in by_cat.items()},
                  missing_by_category={c: sum(1 for i in items if i["category"] == c) for c in _CATEGORIES},
                  key_interfaces=len(key_ifaces),
                  uncovered_interfaces=len({(i["instance"], i["ifIndex"]) for i in items}))


def rule_quality(rules: list[dict]) -> dict[str, Any]:
    items = []
    for r in rules:
        problems = []
        if not r.get("duration"):
            problems.append("no_for")
        ann = r.get("annotations") or {}
        if not (ann.get("runbook") or ann.get("runbook_url")):
            problems.append("no_runbook")
        labels = r.get("labels") or {}
        if labels.get("severity") not in ("critical", "warning"):
            problems.append("bad_severity")
        if any("$value" in str(v) or ".Value" in str(v) for v in labels.values()):
            problems.append("high_cardinality_label")
        if r.get("health") == "err":
            problems.append("eval_error")
        if problems:
            items.append({"rule": r.get("name", ""), "problems": problems,
                          "error": r.get("lastError") or None})
    return _check("rule_quality", WARN if items else OK, items, total_rules=len(rules))


async def _vec(expr: str) -> list:
    return ((await prom_client.query(expr)) or {}).get("result") or []


async def run() -> dict[str, Any]:
    devices, ifaces_db = await asyncio.gather(
        asyncio.to_thread(store.list_devices),
        asyncio.to_thread(store.all_interfaces),
    )
    checks: list[dict[str, Any]] = []
    try:
        up, flaky, slow, undescribed, rules_data = await asyncio.gather(
            _vec(f"up{{{SNMP}}}"),
            _vec(f"1 - avg_over_time(up{{{SNMP}}}[1h]) > 0"),
            _vec(f"max by (instance) (snmp_scrape_duration_seconds{{{SNMP}}}) > {SLOW_SCRAPE_S:g}"),
            _vec(f'ifAdminStatus{{{SNMP},ifAlias=""}} == 1'),
            prom_client.rules(type="alert"),
        )
    except prom_client.SourceError as e:
        return {"error": str(e), "checks": [
            _check("not_collected", UNKNOWN, []), _check("snmp_failures", UNKNOWN, [])]}
    targets = {_m(s).get("instance", "") for s in up}
    rules = alert_rules(rules_data)
    ignored = {(i["instance"], i["if_index"]) for i in ifaces_db if i["policy"] == "ignore"}
    key = [{"instance": i["instance"], "ifIndex": i["if_index"], "ifName": i["if_name"],
            "ifAlias": i["if_alias"], "policy": i["policy"]}
           for i in ifaces_db
           if i["policy"] == "critical" or (i["policy"] == "default" and i["if_alias"] and i["admin_status"] == 1)]
    checks += [
        not_collected(devices, targets),
        not_in_inventory(devices, targets),
        snmp_failures(up, flaky, slow),
        missing_description(undescribed, ignored),
        key_interface_rules(rules, key),
        rule_quality(rules),
    ]
    return {"checks": checks}
