# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network rule pack: one-click install into the Prometheus rules directory, and
per-rule on/off.

The pack text is a content asset: a signed content pack (content_store) may ship
`rulepack.network` to update it without a new image; otherwise the file in the
image (`content/network/rule_pack/network.rules.yml`) is the floor — the same
mechanism E uses for prompts.

Installed file: `<RST_PROM_RULES_DIR>/rst-network-pack.yml`, the pack minus the
rules switched off. Switching a rule while the pack is installed rewrites the
file and reloads Prometheus right away; if Prometheus refuses, the switch is
undone. Switches live in `rst_rule_pack_state` (absent = on).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

from . import alert_rules, content_store, db

PACK = "network"
ASSET_ID = "rulepack.network"
FILE = "rst-network-pack.yml"
_EMBEDDED = Path(__file__).parent / "content" / "network" / "rule_pack" / "network.rules.yml"


def source_text() -> str:
    return content_store.get(ASSET_ID, _EMBEDDED.read_text(encoding="utf-8"))


def _rule_keys(groups: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any], str]]:
    """(group name, rule, key) for every rule. Key = group/name, with #n for a
    name repeated inside one group (the pack has per-vendor variants)."""
    out, seen = [], {}
    for g in groups:
        for r in g.get("rules") or []:
            base = f"{g['name']}/{r.get('alert') or r.get('record')}"
            seen[base] = seen.get(base, 0) + 1
            out.append((g["name"], r, base if seen[base] == 1 else f"{base}#{seen[base]}"))
    return out


def disabled_keys() -> set[str]:
    if not db.enabled():
        return set()
    return {r["rule_key"] for r in db.rows(
        "SELECT rule_key FROM rst_rule_pack_state WHERE pack=%s AND NOT enabled", (PACK,))}


def render(text: str, disabled: set[str]) -> tuple[str, int]:
    """Installed file content and how many rules it carries."""
    groups = (yaml.safe_load(text) or {}).get("groups") or []
    keep: dict[str, list] = {}
    for gname, rule, key in _rule_keys(groups):
        if key not in disabled:
            keep.setdefault(gname, []).append(rule)
    out = [{**{k: v for k, v in g.items() if k != "rules"}, "rules": keep[g["name"]]}
           for g in groups if keep.get(g["name"])]
    body = yaml.safe_dump({"groups": out}, allow_unicode=True, sort_keys=False, width=1000)
    return alert_rules._HEADER + body, sum(len(v) for v in keep.values())


def _installed_path() -> Path | None:
    try:
        p = alert_rules.rules_dir() / FILE
    except alert_rules.RulesDirMissing:
        return None
    return p if p.exists() else None


def _reads(expr: str, metric: str) -> bool:
    return re.search(rf"(?<![\w:]){re.escape(metric)}(?![\w:])", expr or "") is not None


def dependents(rules: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Recording-rule name → alerting rules that read it, directly or through
    other recording rules (by metric name in the expression). ``rules``: raw
    Prometheus rule dicts that are in effect (enabled pack rules + active
    managed rules)."""
    out: dict[str, list[str]] = {}
    for root in {r["record"] for r in rules if r.get("record")}:
        names, alerts, grew = {root}, [], True
        while grew:  # ponytail: O(rules × depth) rescan; packs are tens of rules
            grew = False
            for r in rules:
                if r.get("record") in names or not any(_reads(r.get("expr", ""), n) for n in names):
                    continue
                if r.get("record"):
                    names.add(r["record"])
                    grew = True
                elif r.get("alert") and r["alert"] not in alerts:
                    alerts.append(r["alert"])
        out[root] = alerts
    return out


def _managed_active() -> list[dict[str, Any]]:
    try:
        return [m["rule"] for m in alert_rules.active() if isinstance(m.get("rule"), dict)] if db.enabled() else []
    except Exception:  # noqa: BLE001 — a hint, not worth failing the pack page over
        return []


def status() -> dict[str, Any]:
    text = source_text()
    groups = (yaml.safe_load(text) or {}).get("groups") or []
    off = disabled_keys()
    keyed = _rule_keys(groups)
    deps = dependents([r for _, r, k in keyed if k not in off] + _managed_active())
    rules = []
    for gname, r, key in keyed:
        rules.append({
            "key": key, "group": gname, "name": r.get("alert") or r.get("record"),
            "kind": "alerting" if r.get("alert") else "recording",
            "expr": r.get("expr"), "for": r.get("for"),
            "severity": (r.get("labels") or {}).get("severity"),
            "summary": (r.get("annotations") or {}).get("summary"),
            "enabled": key not in off,
            # Alerting rules (pack + approved) that stop working if this recording rule goes off.
            "depended_by": deps.get(r["record"], []) if r.get("record") else [],
        })
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    last = None
    if db.enabled():
        rows = db.rows("SELECT sha256, rule_count, actor, installed_at FROM rst_rule_pack_installs"
                       " WHERE pack=%s ORDER BY id DESC LIMIT 1", (PACK,))
        last = alert_rules._iso(rows[0]) if rows else None
    return {
        "pack": PACK, "source_version": content_store.active_version() or "builtin",
        "sha256": sha, "installed": _installed_path() is not None, "last_install": last,
        "outdated": bool(last and last["sha256"] != sha), "rules": rules,
        "dir": alert_rules.dir_status(),
    }


async def install(actor: str | None) -> dict[str, Any]:
    """Caller holds alert_rules.write_lock."""
    text = source_text()
    content, count = render(text, disabled_keys())
    await alert_rules.write_and_reload(FILE, content)
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if db.enabled():
        db.run("INSERT INTO rst_rule_pack_installs (pack, sha256, rule_count, actor)"
               " VALUES (%s,%s,%s,%s)", (PACK, sha, count, actor))
    return {"installed": True, "rule_count": count, "sha256": sha}


async def uninstall() -> None:
    await alert_rules.write_and_reload(FILE, None)


def _set(key: str, enabled: bool, actor: str | None) -> None:
    db.run("INSERT INTO rst_rule_pack_state (pack, rule_key, enabled, updated_by) VALUES (%s,%s,%s,%s)"
           " ON CONFLICT (pack, rule_key) DO UPDATE SET enabled=EXCLUDED.enabled,"
           " updated_by=EXCLUDED.updated_by, updated_at=now()", (PACK, key, enabled, actor))


async def toggle(key: str, enabled: bool, actor: str | None) -> dict[str, Any]:
    """Caller holds alert_rules.write_lock. KeyError for an unknown key."""
    groups = (yaml.safe_load(source_text()) or {}).get("groups") or []
    if key not in {k for _, _, k in _rule_keys(groups)}:
        raise KeyError(key)
    was = key not in disabled_keys()
    _set(key, enabled, actor)
    if _installed_path() is not None and was != enabled:
        try:
            content, _ = render(source_text(), disabled_keys())
            await alert_rules.write_and_reload(FILE, content)
        except Exception:
            _set(key, was, actor)
            raise
    return {"key": key, "enabled": enabled, "reloaded": _installed_path() is not None}
