# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert rules: structure check, write + reload + restore, the submit → approve
→ remove → rollback flow with versions and audit, and the network rule pack."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import alert_rules, main, prom_client, rule_pack  # noqa: E402

GOOD = {"alert": "LinkDown", "expr": 'ifOperStatus{ifAlias!=""} == 2', "for": "2m",
        "labels": {"severity": "critical"}, "annotations": {"summary": "{{ $labels.ifName }} down"}}


@pytest.mark.parametrize("rule,needle", [
    ({"expr": "up"}, "exactly one"),
    ({"alert": "A", "record": "b", "expr": "up"}, "exactly one"),
    ({**GOOD, "for": "five minutes"}, "duration"),
    ({**GOOD, "labels": {"severity": "info"}}, "severity"),
    ({**GOOD, "labels": {"severity": "warning", "bad-name": "x"}}, "invalid"),
    ({**GOOD, "oops": 1}, "unknown field"),
    ({"record": "bad name", "expr": "up"}, "metric name"),
    ({"record": "job:up:sum", "expr": "sum(up)", "for": "5m"}, "unknown field"),
    ({**GOOD, "expr": ""}, "expr"),
])
def test_check_rule_rejects(rule, needle):
    assert any(needle in e for e in alert_rules.check_rule(rule)), alert_rules.check_rule(rule)


def test_render_writes_keys_in_reading_order():
    shuffled = {"annotations": GOOD["annotations"], "labels": GOOD["labels"], "for": "2m",
                "expr": GOOD["expr"], "alert": "LinkDown"}
    body = alert_rules.render([shuffled])
    assert body.index("alert:") < body.index("expr:") < body.index("for:") < body.index("labels:")


def test_check_rule_accepts_alert_and_record():
    assert alert_rules.check_rule(GOOD) == []
    assert alert_rules.check_rule({"record": "job:up:sum", "expr": "sum(up)"}) == []


@pytest.fixture
def prom(monkeypatch, tmp_path):
    """Rules dir in tmp; reload and validate faked. `state["refuse"]` makes the
    next reload fail (Prometheus refusing the file)."""
    monkeypatch.setenv("RST_PROM_RULES_DIR", str(tmp_path))
    state = {"reloads": 0, "refuse": False, "seen": []}

    async def reload(**_):
        state["reloads"] += 1
        state["seen"].append((tmp_path / alert_rules.GENERATED_FILE).read_text(encoding="utf-8")
                             if (tmp_path / alert_rules.GENERATED_FILE).exists() else None)
        if state["refuse"]:
            state["refuse"] = False
            raise prom_client.SourceError("err parsing rules", status=500)

    async def validate(expr, **_):
        return {"ok": "bad(" not in expr, "error": "parse error", "unverified": False,
                "formatted": None}
    monkeypatch.setattr(prom_client, "reload", reload)
    monkeypatch.setattr(prom_client, "validate", validate)
    state["dir"] = tmp_path
    return state


def test_refused_reload_restores_previous_file(prom):
    f = prom["dir"] / "x.yml"
    f.write_text("old", encoding="utf-8")
    prom["refuse"] = True
    with pytest.raises(alert_rules.ReloadFailed):
        asyncio.run(alert_rules.write_and_reload("x.yml", "new"))
    assert f.read_text(encoding="utf-8") == "old"
    assert prom["seen"] == [None, None]  # (generated file untouched) two reloads: try + restore
    prom["refuse"] = True
    with pytest.raises(alert_rules.ReloadFailed):
        asyncio.run(alert_rules.write_and_reload("new.yml", "x"))
    assert not (prom["dir"] / "new.yml").exists()


@pytest.fixture
def events(monkeypatch):
    out = []

    async def fake_write(action, **kw):
        out.append((action, kw.get("outcome", "success"), kw.get("index")))
    monkeypatch.setattr("backend.audit.write_event", fake_write)
    return out


def _loaded(prom):
    text = (prom["dir"] / alert_rules.GENERATED_FILE).read_text(encoding="utf-8")
    groups = yaml.safe_load(text)["groups"]
    return [r.get("alert") or r.get("record") for g in groups for r in g["rules"]]


def test_submit_approve_remove_rollback(pg, prom, events):
    c = TestClient(main.app)
    assert c.post("/api/alert-rules", json={"rule": {**GOOD, "expr": "bad("}}).status_code == 422
    r1 = c.post("/api/alert-rules", json={"rule": GOOD, "source": "generated"}).json()["rule"]
    r2 = c.post("/api/alert-rules", json={"rule": {"record": "job:up:sum", "expr": "sum(up)"}}).json()["rule"]
    assert r1["status"] == "pending" and not (prom["dir"] / alert_rules.GENERATED_FILE).exists()

    a1 = c.post(f"/api/alert-rules/{r1['id']}/approve").json()
    assert a1["status"] == "active" and _loaded(prom) == ["LinkDown"]
    assert c.post(f"/api/alert-rules/{r1['id']}/approve").status_code == 409

    # Prometheus refuses the second → file and status unchanged
    prom["refuse"] = True
    r = c.post(f"/api/alert-rules/{r2['id']}/approve")
    assert r.status_code == 502 and r.json()["code"] == "prom_reload_failed"
    assert _loaded(prom) == ["LinkDown"]
    assert c.get("/api/alert-rules").json()["rules"][0]["status"] == "pending"

    a2 = c.post(f"/api/alert-rules/{r2['id']}/approve").json()
    assert _loaded(prom) == ["LinkDown", "job:up:sum"]
    assert c.delete(f"/api/alert-rules/{r1['id']}").json()["status"] == "removed"
    assert _loaded(prom) == ["job:up:sum"]

    back = c.post("/api/alert-rules/rollback", json={"version": a2["version"]}).json()
    assert sorted(back["active"]) == sorted([r1["id"], r2["id"]])
    assert _loaded(prom) == ["LinkDown", "job:up:sum"]
    listing = c.get("/api/alert-rules").json()
    assert {r["status"] for r in listing["rules"]} == {"active"}
    assert [v["action"] for v in listing["versions"]] == ["rollback", "remove", "approve", "approve"]
    assert c.post("/api/alert-rules/rollback", json={"version": 999}).status_code == 404

    r3 = c.post("/api/alert-rules", json={"rule": GOOD}).json()["rule"]
    assert c.post(f"/api/alert-rules/{r3['id']}/reject").json()["status"] == "rejected"

    actions = [(a, o) for a, o, _ in events]
    assert ("rule_submit", "error") in actions
    assert ("rule_deploy", "error") in actions
    for a in ("rule_deploy", "rule_remove", "rule_rollback", "rule_reject"):
        assert (a, "success") in actions


def test_rules_dir_missing_is_a_clear_error(pg, monkeypatch, events):
    monkeypatch.delenv("RST_PROM_RULES_DIR", raising=False)

    async def validate(expr, **_):
        return {"ok": True, "error": None, "unverified": False}
    monkeypatch.setattr(prom_client, "validate", validate)
    c = TestClient(main.app)
    rid = c.post("/api/alert-rules", json={"rule": GOOD}).json()["rule"]["id"]
    r = c.post(f"/api/alert-rules/{rid}/approve")
    assert r.status_code == 503 and r.json()["code"] == "rules_dir_not_configured"


def test_approve_refuses_unverified_expression(pg, prom, monkeypatch):
    async def unverified(expr, **_):
        return {"ok": True, "error": None, "unverified": True}
    c = TestClient(main.app)
    rid = c.post("/api/alert-rules", json={"rule": GOOD}).json()["rule"]["id"]
    monkeypatch.setattr(prom_client, "validate", unverified)
    assert c.post(f"/api/alert-rules/{rid}/approve").status_code == 422


# ───────────────────────────── rule pack ─────────────────────────────


def test_pack_keys_are_unique_and_render_drops_disabled():
    text = rule_pack.source_text()
    groups = yaml.safe_load(text)["groups"]
    keys = [k for _, _, k in rule_pack._rule_keys(groups)]
    assert len(keys) == len(set(keys)) > 10
    full, n = rule_pack.render(text, set())
    off = keys[-1]
    less, m = rule_pack.render(text, {off})
    assert m == n - 1
    assert yaml.safe_load(full)["groups"] and full.startswith("# Managed by")


def test_recording_rule_dependents_follow_chains_by_metric_name():
    rules = [
        {"record": "net:temp:celsius", "expr": "entPhySensorValue"},
        {"record": "net:temp:max", "expr": "max by (instance) (net:temp:celsius)"},
        {"alert": "TempHigh", "expr": "net:temp:max > 75"},
        {"alert": "TempRaw", "expr": "net:temp:celsius > 90"},
        {"alert": "Unrelated", "expr": "net:temp:celsius_other > 1"},  # prefix only, not a reference
    ]
    deps = rule_pack.dependents(rules)
    assert sorted(deps["net:temp:celsius"]) == ["TempHigh", "TempRaw"]
    assert deps["net:temp:max"] == ["TempHigh"]
    # The real pack: CPU alert reads the CPU recording rule.
    st = rule_pack.status()
    cpu = next(r for r in st["rules"] if r["name"] == "network:device_cpu_usage:max_percent")
    assert "NetworkDeviceCpuHigh" in cpu["depended_by"]


def test_pack_install_toggle_uninstall(pg, prom, events):
    c = TestClient(main.app)
    st = c.get("/api/rule-pack").json()
    assert st["installed"] is False and all(r["enabled"] for r in st["rules"])
    out = c.post("/api/rule-pack/install").json()
    f = prom["dir"] / rule_pack.FILE
    assert f.exists() and out["rule_count"] == len(st["rules"])

    key = next(r["key"] for r in st["rules"] if r["kind"] == "alerting")
    assert c.post("/api/rule-pack/toggle", json={"key": key, "enabled": False}).json()["reloaded"]
    after = c.get("/api/rule-pack").json()
    assert next(r for r in after["rules"] if r["key"] == key)["enabled"] is False
    names = [r.get("alert") or r.get("record")
             for g in yaml.safe_load(f.read_text(encoding="utf-8"))["groups"] for r in g["rules"]]
    assert len(names) == out["rule_count"] - 1

    prom["refuse"] = True  # refused → the switch is undone
    assert c.post("/api/rule-pack/toggle", json={"key": key, "enabled": True}).status_code == 502
    assert next(r for r in c.get("/api/rule-pack").json()["rules"] if r["key"] == key)["enabled"] is False

    assert c.post("/api/rule-pack/toggle", json={"key": "nope", "enabled": True}).status_code == 404
    assert after["last_install"]["rule_count"] == out["rule_count"]
    c.post("/api/rule-pack/uninstall")
    assert not f.exists()
    assert {"rule_pack_install", "rule_pack_toggle", "rule_pack_uninstall"} <= {a for a, _, _ in events}
