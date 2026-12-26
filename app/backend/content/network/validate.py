# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Validate the network content pack (YAML parse + required fields + cross references).

Usage:
    python validate.py                     # check everything, exit 1 on any error
    python validate.py --emit-promql OUT   # also write every PromQL expression (dictionary
                                           # examples + eval set) into a Prometheus rules file
                                           # so `promtool check rules OUT` can syntax-check them
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
errors: list[str] = []


def err(where: str, msg: str) -> None:
    errors.append(f"{where}: {msg}")


def load(path: Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        err(str(path.relative_to(ROOT)), "file not found")
        return None
    except yaml.YAMLError as e:
        err(str(path.relative_to(ROOT)), f"YAML parse error: {e}")
        return None


def need(obj: dict, keys: list[str], where: str) -> None:
    for k in keys:
        if k not in obj or obj[k] in (None, ""):
            err(where, f"missing '{k}'")


def check_dictionary(exprs: list[tuple[str, str]]) -> int:
    n = 0
    for f in sorted((ROOT / "metric_dictionary").glob("*.yaml")):
        doc = load(f)
        if doc is None:
            continue
        need(doc, ["source", "naming_basis", "vendors", "metrics"], f.name)
        for m in doc.get("metrics") or []:
            where = f"{f.name}:{m.get('name')}"
            need(m, ["name", "type", "unit", "description_zh", "description_en", "vendors"], where)
            if m.get("type") not in ("counter", "gauge", "histogram"):
                err(where, f"bad type {m.get('type')!r}")
            for i, p in enumerate(m.get("promql") or []):
                need(p, ["desc_zh", "desc_en", "expr"], f"{where}#promql{i}")
                exprs.append((f"dict_{f.stem}_{m.get('name')}_{i}", p.get("expr", "")))
            n += 1
    return n


def lab_modules() -> set[str] | None:
    """Module names defined in the lab's snmp_exporter config, when the lab is in the repo."""
    snmp_yml = ROOT.parents[3] / "lab" / "snmp_exporter" / "snmp.yml"
    if not snmp_yml.exists():
        return None
    return set((yaml.safe_load(snmp_yml.read_text(encoding="utf-8")) or {}).get("modules", {}))


def check_vendors() -> int:
    doc = load(ROOT / "vendors.yaml") or {}
    entries = (doc.get("vendors") or []) + [doc.get("fallback") or {}]
    known = lab_modules()
    for v in entries:
        where = f"vendors.yaml:{v.get('id')}"
        need(v, ["id", "name_zh", "name_en", "tier", "dictionaries", "snmp_exporter_modules"], where)
        for d in v.get("dictionaries") or []:
            if not (ROOT / "metric_dictionary" / d).exists():
                err(where, f"dictionary {d} not found")
        mods = v.get("snmp_exporter_modules") or {}
        if not isinstance(mods, dict) or "default" not in mods:
            err(where, "snmp_exporter_modules must be a mapping with a 'default' list")
            continue
        for dtype, lst in mods.items():
            for m in lst or []:
                if known is not None and m not in known:
                    err(where, f"module {m} ({dtype}) not defined in lab/snmp_exporter/snmp.yml")
    return len(entries)


def check_deploy_snmp() -> int | None:
    """deploy/snmp_exporter (generated from real MIBs) must define every vendors.yaml module and serve every
    verified dictionary metric at the dictionary's OID. Skipped when the repo's deploy/ dir is absent."""
    d = ROOT.parents[3] / "deploy" / "snmp_exporter"
    if not (d / "snmp.yml").exists():
        return None
    oids: dict[str, set[str]] = {}
    modules: set[str] = set()
    for f in ("snmp.yml", "sangfor.snmp.yml"):
        for mod, body in ((load(d / f) or {}).get("modules") or {}).items():
            modules.add(mod)
            for m in body.get("metrics") or []:
                name = m["name"] + ("_info" if m.get("type") == "EnumAsInfo" else "")
                oids.setdefault(name, set()).add(str(m["oid"]))
    vdoc = load(ROOT / "vendors.yaml") or {}
    for v in (vdoc.get("vendors") or []) + [vdoc.get("fallback") or {}]:
        for lst in (v.get("snmp_exporter_modules") or {}).values():
            for mod in lst or []:
                if mod not in modules:
                    err(f"vendors.yaml:{v.get('id')}", f"module {mod} not in deploy/snmp_exporter")
    n = 0
    for f in sorted((ROOT / "metric_dictionary").glob("*.yaml")):
        for m in (load(f) or {}).get("metrics") or []:
            if not m.get("oid") or m.get("oid_verified") is False:
                continue
            n += 1
            if str(m["oid"]) not in oids.get(m["name"], set()):
                err(f"{f.name}:{m['name']}", f"deploy/snmp_exporter has {sorted(oids.get(m['name'], []))}, dictionary says {m['oid']}")
    return n


def check_rules() -> int:
    n = 0
    doc = load(ROOT / "rule_pack" / "network.rules.yml") or {}
    for g in doc.get("groups") or []:
        for r in g.get("rules") or []:
            if "alert" not in r:
                continue
            where = f"network.rules.yml:{r['alert']}"
            need(r, ["expr", "for", "labels", "annotations"], where)
            if (r.get("labels") or {}).get("severity") not in ("critical", "warning", "info"):
                err(where, "labels.severity must be critical/warning/info")
            ann = r.get("annotations") or {}
            need(ann, ["summary", "summary_zh", "description", "description_zh", "runbook"], where)
            rb = ann.get("runbook")
            if rb and not (ROOT / rb).exists():
                err(where, f"runbook {rb} not found")
            n += 1
    tests = list((ROOT / "rule_pack" / "tests").glob("*.yml"))
    tested = set()
    for t in tests:
        tdoc = load(t) or {}
        for case in tdoc.get("tests") or []:
            for a in case.get("alert_rule_test") or []:
                tested.add(a.get("alertname"))
    for g in doc.get("groups") or []:
        for r in g.get("rules") or []:
            if "alert" in r and r["alert"] not in tested:
                err("rule_pack/tests", f"no promtool test for {r['alert']}")
    return n


def check_eval(exprs: list[tuple[str, str]]) -> Counter:
    doc = load(ROOT / "eval" / "nl2promql.yaml") or {}
    items = doc.get("items") or []
    stats: Counter = Counter()
    seen = set()
    for it in items:
        where = f"nl2promql.yaml:{it.get('id')}"
        need(it, ["id", "question", "lang", "category", "difficulty", "promql"], where)
        if it.get("id") in seen:
            err(where, "duplicate id")
        seen.add(it.get("id"))
        if it.get("lang") not in ("zh", "en"):
            err(where, "lang must be zh/en")
        if it.get("difficulty") not in ("easy", "medium", "hard"):
            err(where, "difficulty must be easy/medium/hard")
        if it.get("lab_expect", "nonempty") not in ("nonempty", "empty", "scenario"):
            err(where, "lab_expect must be nonempty/empty/scenario")
        if it.get("lab_expect") in ("empty", "scenario") and not it.get("lab_note"):
            err(where, "lab_expect empty/scenario needs a lab_note")
        for i, q in enumerate(it.get("promql") or []):
            exprs.append((f"eval_{it.get('id')}_{i}".replace("-", "_"), q))
        stats["total"] += 1
        stats[f"lang:{it.get('lang')}"] += 1
        stats[f"cat:{it.get('category')}"] += 1
        stats[f"diff:{it.get('difficulty')}"] += 1
        for v in it.get("vendors") or []:
            stats[f"vendor:{v}"] += 1
    return stats


def main() -> int:
    exprs: list[tuple[str, str]] = []
    n_metrics = check_dictionary(exprs)
    n_vendors = check_vendors()
    n_alerts = check_rules()
    stats = check_eval(exprs)
    n_deploy = check_deploy_snmp()
    for f in ROOT.rglob("*.y*ml"):  # anything not covered above must at least parse
        load(f)
    runbooks = list((ROOT / "runbooks").glob("*.md"))

    print(f"dictionary metrics: {n_metrics}")
    print(f"vendors (incl. fallback): {n_vendors}")
    print(f"alert rules: {n_alerts}")
    if n_deploy is not None:
        print(f"deploy/snmp_exporter OIDs checked: {n_deploy}")
    print(f"runbooks: {len(runbooks)}")
    print(f"eval items: {stats['total']}  " + "  ".join(f"{k}={v}" for k, v in sorted(stats.items()) if k != "total"))
    print(f"promql expressions collected: {len(exprs)}")

    if "--emit-promql" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--emit-promql") + 1])
        rules = [{"record": f"check:{name}", "expr": e} for name, e in exprs]
        out.write_text(yaml.safe_dump({"groups": [{"name": "syntax", "rules": rules}]}, allow_unicode=True), encoding="utf-8")
        print(f"wrote {out}")

    for e in errors:
        print("ERROR", e)
    print("OK" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
