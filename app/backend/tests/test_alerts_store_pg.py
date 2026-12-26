# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert history in PostgreSQL: Alertmanager poll → rows → list / stats / SSE
changes, and resolution when an alert drops out of Alertmanager."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import main  # noqa: E402
from backend.alerts import broker, store, sync  # noqa: E402
from test_triage import am_alert  # noqa: E402


def test_normalize_maps_alertmanager_fields(monkeypatch):
    monkeypatch.setenv("GRAFANA_URL", "http://graf:3000")
    a = store.normalize(am_alert("f1", "InterfaceDown", "sw-01", "major", ifName="Gi0/1"))
    assert a["alert_id"] == a["fingerprint"] == "f1"
    assert a["severity"] == "warning"  # D4: two levels
    assert a["subject_value"] == "sw-01" and a["expr"] == "up == 0"
    assert a["grafana_url"].startswith("http://graf:3000/explore?")
    assert store.normalize(am_alert("f2", "X", "y", "critical"))["severity"] == "critical"


def test_poll_mirrors_and_resolves(pg, monkeypatch):
    current = [am_alert("f1", "InterfaceDown", "sw-01", "critical"),
               am_alert("f2", "HighCpu", "sw-02", starts="2026-10-05T11:00:00Z")]

    async def fake_alerts(**_):
        return list(current)
    monkeypatch.setattr(sync.am, "alerts", fake_alerts)
    sync._seen.clear()
    q = broker.subscribe()
    try:
        assert asyncio.run(sync.tick()) == {"active": 2, "changed": 2, "resolved": 0}
        assert asyncio.run(sync.tick())["changed"] == 0  # nothing new → nothing pushed
        current.pop()  # HighCpu cleared in Alertmanager
        assert asyncio.run(sync.tick())["resolved"] == 1
        pushed = [q.get_nowait() for _ in range(q.qsize())]
    finally:
        broker.unsubscribe(q)
    assert [p.get("state") for p in pushed] == ["active", "active", "resolved"]

    c = TestClient(main.app)
    all_ = c.get("/api/alerts").json()
    assert all_["history"] is True
    assert [a["fingerprint"] for a in all_["alerts"]] == ["f2", "f1"]  # newest first
    assert all_["alerts"][0]["state"] == "resolved" and all_["alerts"][0]["resolved_at"]
    assert [a["fingerprint"] for a in c.get("/api/alerts?state=open").json()["alerts"]] == ["f1"]
    assert [a["fingerprint"] for a in c.get("/api/alerts?severity=critical").json()["alerts"]] == ["f1"]
    assert [a["fingerprint"] for a in c.get("/api/alerts?q=sw-02").json()["alerts"]] == ["f2"]
    assert c.get("/api/alerts/f1").json()["alertname"] == "InterfaceDown"
    assert c.get("/api/alerts/nope").status_code == 404

    st = c.get("/api/alerts/stats").json()
    assert st["total"] == 2
    assert {d["key"]: d["count"] for d in st["by_severity"]} == {"critical": 1, "warning": 1}
    assert {d["key"] for d in st["by_rule"]} == {"InterfaceDown", "HighCpu"}
    assert sum(d["count"] for d in st["over_time"]) == 2

    # comes back → active again, resolved_at cleared
    current.append(am_alert("f2", "HighCpu", "sw-02", starts="2026-10-05T11:00:00Z"))
    asyncio.run(sync.tick())
    assert c.get("/api/alerts/f2").json()["state"] == "active"


def test_without_database_lists_live_alertmanager(monkeypatch):
    async def fake_alerts(**_):
        return [am_alert("f1", "A", "x"), am_alert("f2", "B", "y", "critical")]
    monkeypatch.setattr("backend.alerts_routes.am.alerts", fake_alerts)
    c = TestClient(main.app)
    body = c.get("/api/alerts?severity=critical").json()
    assert body["history"] is False and [a["fingerprint"] for a in body["alerts"]] == ["f2"]
    assert c.get("/api/alerts/stats").json()["total"] == 2


def test_ack_and_mtta_mttr(pg):
    from backend import db
    from backend.alerts import metrics
    store.sync([store.normalize(am_alert("f1", "InterfaceDown", "sw-01", "critical", site="dc1")),
                store.normalize(am_alert("f2", "HighCpu", "sw-02", site="dc2"))])
    db.run("UPDATE rst_alerts SET starts_at = now() - interval '10 minutes'")
    c = TestClient(main.app)
    assert c.post("/api/alerts/ack", json={"fingerprints": ["f1"]}).json() == {"acked": 1}
    assert c.post("/api/alerts/ack", json={"fingerprints": ["f1"]}).json() == {"acked": 0}  # first kept
    store.sync([store.normalize(am_alert("f2", "HighCpu", "sw-02", site="dc2"))])  # f1 resolves
    db.run("UPDATE rst_alerts SET starts_at = now() - interval '10 minutes'")

    m = metrics.mtta_mttr()
    assert m["total"] == 2 and m["acked"] == 1 and m["resolved"] == 1
    assert 590 < m["mtta_seconds"] < 610 and 590 < m["mttr_seconds"] < 610
    g = {x["key"]: x for x in metrics.mtta_mttr(by="site")["groups"]}
    assert g["dc1"]["acked"] == 1 and g["dc2"]["mtta_seconds"] is None
    assert metrics.mtta_mttr(since="2999-01-01T00:00:00Z")["mtta_seconds"] is None
    assert c.get("/api/alerts/mtt?by=severity").json()["groups"]
    assert c.get("/api/alerts/mtt?by=bad-name").status_code == 400
    assert c.get("/api/alerts/f1").json()["acked_at"]


def test_a_new_firing_needs_a_new_ack(pg):
    from backend.alerts import metrics

    def fire(at: str) -> None:
        store.sync([store.normalize({**am_alert("f1", "InterfaceDown", "sw-01"), "startsAt": at})])

    fire("2026-12-01T00:00:00Z")
    assert store.ack(["f1"], "alice") == 1
    fire("2026-12-01T00:00:00Z")  # the same firing, seen by the next poll
    assert store.get_alert("f1")["acked_by"] == "alice"
    store.sync([])
    fire("2026-12-20T00:00:00Z")
    a = store.get_alert("f1")
    assert a["acked_at"] is None and a["acked_by"] is None
    assert metrics.mtta_mttr()["acked"] == 0
    assert store.ack(["f1"], "bob") == 1
    assert store.get_alert("f1")["acked_by"] == "bob" and metrics.mtta_mttr()["mtta_seconds"] > 0
