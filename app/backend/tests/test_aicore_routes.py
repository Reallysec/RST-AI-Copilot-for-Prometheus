# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""AI-core HTTP routes with Prometheus stubbed out."""
from __future__ import annotations

import os

import pytest

os.environ.pop("RST_GATEWAY_SHARED_SECRET", None)
os.environ.pop("RST_ADMIN_TOKEN", None)

from backend import aicore_routes, corrections, llm, main, metric_dict, prom_client  # noqa: E402


@pytest.fixture
def prom(monkeypatch):
    calls = []

    async def query(expr, time=None, **kw):
        calls.append(("query", expr))
        return {"resultType": "vector",
                "result": [{"metric": {"__name__": "up", "instance": "core-01"}, "value": [1, "1"]}]}

    async def query_range(expr, start, end, step, **kw):
        calls.append(("range", expr, step))
        return {"resultType": "matrix",
                "result": [{"metric": {"instance": "core-01"}, "values": [[1, "1"], [2, "2"]]}]}

    async def validate(expr, **kw):
        return {"ok": True, "error": None, "unverified": False, "formatted": None}

    async def label_values(name, **kw):
        return ["core-01"] if name == "instance" else []

    async def present():
        return {"up", "ifHCInOctets", "ifHighSpeed", "ifOperStatus"}

    monkeypatch.setattr(prom_client, "query", query)
    monkeypatch.setattr(prom_client, "query_range", query_range)
    monkeypatch.setattr(prom_client, "validate", validate)
    monkeypatch.setattr(prom_client, "label_values", label_values)
    monkeypatch.setattr(metric_dict, "present_metric_names", present)
    monkeypatch.setattr(llm, "llm_available", lambda: False)
    monkeypatch.setattr(aicore_routes, "llm_available", lambda: False)
    monkeypatch.setenv("GRAFANA_URL", "http://grafana.example")
    return calls


def _client():
    from fastapi.testclient import TestClient
    return TestClient(main.app)


def test_generate_heuristic_returns_validated_query_and_grafana_link(prom):
    with _client() as c:
        r = c.post("/api/generate", json={"question": "core-01 入向带宽"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "ifHCInOctets" in body["query"]["expr"] and body["confidence"] == "low"
    assert body["grafana_url"].startswith("http://grafana.example/explore?")
    assert body["conversation_id"]


def test_generate_refuses_write_requests(prom):
    with _client() as c:
        body = c.post("/api/generate", json={"question": "删除 core-01 的所有告警"}).json()
    assert body["query"] is None and body["provider"] == "guard"


def test_execute_instant_and_range(prom):
    with _client() as c:
        r1 = c.post("/api/execute", json={"query": {"expr": "up"}})
        r2 = c.post("/api/execute", json={"query": {"expr": "up", "type": "range",
                                                    "start": "now-1h", "end": "now", "step": "1m"}})
        bad = c.post("/api/execute", json={"query": {"expr": ""}})
    assert r1.json()["series_count"] == 1 and r1.json()["resultType"] == "vector"
    assert r2.json()["resultType"] == "matrix" and ("range", "up", 60.0) in prom
    assert bad.status_code == 400 and bad.json()["code"] == "promql_invalid"


def test_execute_maps_prometheus_errors(prom, monkeypatch):
    async def broken(expr, time=None, **kw):
        raise prom_client.SourceError("parse error at char 3")

    monkeypatch.setattr(prom_client, "query", broken)
    with _client() as c:
        r = c.post("/api/execute", json={"query": {"expr": "up("}})
    assert r.status_code == 400 and r.json()["code"] == "prometheus_query_failed"


def test_metric_dictionary_with_live_presence(prom):
    with _client() as c:
        body = c.get("/api/metric-dictionary?live=1").json()
    assert len(body["entries"]) > 100 and body["vendors"]
    assert body["live"]["reachable"] is True
    assert "up" in body["live"]["present"]


def test_follow_up_correction_is_captured_for_admin(prom, monkeypatch):
    captured = []

    async def capture(**kw):
        captured.append(kw)

    monkeypatch.setattr(corrections, "capture", capture)
    monkeypatch.setattr(aicore_routes, "is_admin", lambda r: True)
    with _client() as c:
        cid = c.post("/api/generate", json={"question": "core-01 入向带宽"}).json()["conversation_id"]
        c.post("/api/generate", json={"question": "不对，上行口要看 ifAlias 含 UP- 的", "conversation_id": cid})
    assert captured and captured[0]["question"] == "core-01 入向带宽"


def test_investigate_without_llm_reports_evidence_and_runbooks(prom, monkeypatch):
    from backend import feature_unlock, investigate

    async def kb(fa, masker):
        return [{"doc_id": "d1", "title": "接口中断", "content": "x", "score": 1.0, "match": "runbook",
                 "metadata": {"runbook_id": "interface_down"}}]

    monkeypatch.setattr(investigate, "llm_available", lambda: False)
    ee = feature_unlock.load_ee("agentic_investigate")
    if ee is not None:
        monkeypatch.setattr(ee, "llm_available", lambda: False)
    monkeypatch.setattr(investigate, "kb_for_alert", kb)
    with _client() as c:
        r = c.post("/api/investigate-alert", json={"alert": {
            "labels": {"alertname": "NetworkInterfaceDown", "instance": "core-01", "ifIndex": "3",
                       "severity": "critical"},
            "annotations": {"summary": "down"}}})
    body = r.json()
    assert r.status_code == 200, r.text
    assert body["degraded"] is True and body["severity"] == "critical"
    assert body["degraded_reason"] == "no_llm"  # the UI says "no model", not "unparseable output"
    assert any('ifOperStatus{instance="core-01", ifIndex="3"}' == e["query"] for e in body["evidence"])
    assert body["kb_sources"][0]["runbook_id"] == "interface_down"
