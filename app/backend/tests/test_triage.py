# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Triage over Alertmanager alerts — clustering (sealed core), scoring merge,
degraded fallback, device context, escalate."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import main, triage, user_state  # noqa: E402
from conftest import premium_core  # noqa: E402


def am_alert(fp, name, instance, severity="warning", starts="2026-10-05T10:00:00Z", **labels):
    return {"fingerprint": fp, "startsAt": starts, "endsAt": "2026-10-05T12:00:00Z",
            "generatorURL": "http://prom/graph?g0.expr=up+%3D%3D+0",
            "labels": {"alertname": name, "instance": instance, "severity": severity, **labels},
            "annotations": {"summary": f"{name} on {instance}"},
            "status": {"state": "active", "silencedBy": [], "inhibitedBy": []}}


ALERTS = [
    am_alert("f1", "InterfaceDown", "sw-01", vendor="huawei", role="core", site="dc1"),
    am_alert("f2", "InterfaceDown", "sw-02", vendor="h3c", role="access"),
    am_alert("f3", "DeviceUnreachable", "fw-01", "critical", starts="2026-10-05T09:00:00Z"),
    am_alert("f4", "HighCpu", "sw-01"),
    am_alert("f5", "HighCpu", "sw-01", starts="2026-10-05T11:00:00Z"),
]


def test_each_subject_keeps_its_own_first_seen():
    # An investigation of one device anchors its window at that device's start, not at the
    # cluster's earliest member (another device, maybe days earlier).
    core = premium_core("alert_triage")
    from backend.alerts.store import normalize
    alerts = [am_alert("a1", "PortDown", "sw-01", starts="2026-10-05T11:00:00Z"),
              am_alert("a2", "PortDown", "sw-02", starts="2026-10-01T08:00:00Z"),
              am_alert("a3", "PortDown", "sw-01", starts="2026-10-05T10:30:00Z")]
    (c,) = core["cluster_alerts"]([normalize(a) for a in alerts])
    seen = {s["instance"]: s["first_seen"] for s in c["subjects"]}
    assert seen == {"sw-01": "2026-10-05T10:30:00Z", "sw-02": "2026-10-01T08:00:00Z"}
    assert c["first_seen"] == "2026-10-01T08:00:00Z"


def test_cluster_by_alertname_worst_severity_first():
    core = premium_core("alert_triage")
    from backend.alerts.store import normalize
    clusters = core["cluster_alerts"]([normalize(a) for a in ALERTS])
    by = {c["alertname"]: c for c in clusters}
    assert set(by) == {"InterfaceDown", "DeviceUnreachable", "HighCpu"}
    # critical first; then more devices beats more alerts
    assert [c["alertname"] for c in clusters] == ["DeviceUnreachable", "InterfaceDown", "HighCpu"]
    assert [c["priority_rank"] for c in clusters] == [1, 2, 3]
    assert by["InterfaceDown"]["subject_count"] == 2
    assert by["InterfaceDown"]["subjects"][0] == {"instance": "sw-01", "vendor": "huawei",
                                                  "role": "core", "site": "dc1",
                                                  "first_seen": "2026-10-05T10:00:00Z"}
    assert by["HighCpu"]["count"] == 2 and by["HighCpu"]["subject_count"] == 1
    assert by["HighCpu"]["first_seen"] < by["HighCpu"]["last_seen"]
    # stable id: dispositions are stored under it
    assert core["cluster_alerts"]([normalize(ALERTS[0])])[0]["cluster_id"] == by["InterfaceDown"]["cluster_id"]


def test_merge_keeps_baseline_when_unscored_and_sinks_false_positives():
    core = premium_core("alert_triage")
    from backend.alerts.store import normalize
    clusters = core["cluster_alerts"]([normalize(a) for a in ALERTS])
    ids = {c["alertname"]: c["cluster_id"] for c in clusters}
    scores = {ids["HighCpu"]: {"severity": "critical", "priority_rank": 1, "recommendation": "x"},
              ids["DeviceUnreachable"]: {"severity": "critical", "priority_rank": 2,
                                         "is_likely_fp": True, "fp_reason": "割接"}}
    merged = core["renormalize_ranks"]([core["merge_cluster"](c, scores.get(c["cluster_id"]))
                                        for c in clusters])
    assert [c["alertname"] for c in merged] == ["HighCpu", "InterfaceDown", "DeviceUnreachable"]
    assert [c["priority_rank"] for c in merged] == [1, 2, 3]
    assert merged[1]["scored"] is False and merged[1]["severity"] == "warning"
    assert all("_sample" not in c for c in merged)


class _Router:
    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.calls = reply, fail, []

    async def chat_completion(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("llm down")

        class M:
            content = self.reply

        class C:
            message = M()

        class R:
            choices = [C()]

        return R(), object()


@pytest.fixture(autouse=True)
def model_configured(monkeypatch):
    monkeypatch.setattr(triage, "llm_available", lambda: True)


@pytest.fixture
def no_rag(monkeypatch):
    async def ident(prompt, **_):
        return prompt, 0
    monkeypatch.setattr(triage, "augment_prompt_meta", ident)


def test_fetches_alertmanager_and_degrades_when_llm_fails(monkeypatch, no_rag):
    seen = {}

    async def fake_alerts(**kw):
        seen.update(kw)
        return ALERTS
    monkeypatch.setattr(triage.am, "alerts", fake_alerts)
    monkeypatch.setattr(triage, "get_router", lambda: _Router(fail=True))
    res = asyncio.run(triage.triage_alerts())
    assert seen == {"active": True, "silenced": False, "inhibited": False}
    assert res["source"] == "alertmanager" and res["total_alerts"] == 5
    assert res["degraded"] is True and res["scored_clusters"] == 0
    assert [c["alertname"] for c in res["clusters"]][0] == "DeviceUnreachable"


def test_without_a_model_ranks_baseline_and_says_why(monkeypatch, no_rag):
    router = _Router(fail=True)
    monkeypatch.setattr(triage, "llm_available", lambda: False)
    monkeypatch.setattr(triage, "get_router", lambda: router)
    res = asyncio.run(triage.triage_alerts(ALERTS))
    assert router.calls == []  # no doomed model calls
    assert res["degraded"] is True and res["scored_clusters"] == 0
    assert "未配置大模型" in res["degraded_reason"] or "No model is configured" in res["degraded_reason"]
    assert [c["alertname"] for c in res["clusters"]][0] == "DeviceUnreachable"


def test_scores_merge_and_device_context_and_masking(monkeypatch, no_rag):
    core = premium_core("alert_triage")
    from backend.alerts.store import normalize
    cid = core["cluster_alerts"]([normalize(ALERTS[0])])[0]["cluster_id"]
    router = _Router(json.dumps({"clusters": [{"cluster_id": cid, "severity": "critical",
                                               "priority_rank": 1, "recommendation": "查 sw-01 光模块",
                                               "fault_type": "链路中断", "should_escalate": True}]}))
    monkeypatch.setattr(triage, "get_router", lambda: router)

    async def inv(instances):
        return {"sw-02": {"owner": "net-team", "role": "core"}}
    monkeypatch.setattr(triage, "device_context", inv)
    res = asyncio.run(triage.triage_alerts(ALERTS[:2]))
    c = res["clusters"][0]
    assert res["source"] == "request"
    assert c["scored"] and c["severity"] == "critical" and c["should_escalate"] is True
    assert c["fault_type"] == "链路中断"
    assert {"instance": "sw-02", "vendor": "h3c", "role": "core", "owner": "net-team",
            "first_seen": "2026-10-05T10:00:00Z"} in c["subjects"]
    user_msg = router.calls[0]["messages"][1]["content"]
    assert "InterfaceDown" in user_msg


def test_escalate_records_state_and_audit(monkeypatch):
    puts, events = [], []

    async def fake_put(owner, kind, key, value, by):
        puts.append((owner, kind, key, value))
    monkeypatch.setattr(user_state, "put", fake_put)

    async def fake_write(action, **kw):
        events.append((action, kw))
    monkeypatch.setattr("backend.audit.write_event", fake_write)
    found = []

    async def fake_finding(finding, ref, *, escalation=False):
        assert escalation is True  # escalations honour the target's escalation switch
        found.append(finding)
        return 2
    from backend.notify import outbox
    monkeypatch.setattr(outbox, "dispatch_finding", fake_finding)
    c = TestClient(main.app)
    r = c.post("/api/triage/escalate", json={"cluster": {"cluster_id": "c_1", "alertname": "X",
                                                         "severity": "critical",
                                                         "subjects": [{"instance": "sw-01"}]}})
    assert r.status_code == 200, r.text
    assert r.json()["dispatched"] == 2
    assert found[0]["title"] == "[升级] X" and found[0]["instance"] == "sw-01"
    assert puts == [("_team", "triage_status", "c_1", "escalated")]
    assert [e[0] for e in events] == ["triage_escalate", "notify_send"]
    assert events[0][1]["extra"]["subjects"] == ["sw-01"]
    assert c.post("/api/triage/escalate", json={"cluster": {}}).status_code == 400
