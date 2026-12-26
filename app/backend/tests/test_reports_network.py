# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network report: sections from (faked) Prometheus, degradation, rendering,
custom range, and the PostgreSQL archive + export endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend import alertmanager_client, prom_client, report_agg, reports

END = datetime(2026, 10, 5, 0, 0, tzinfo=timezone.utc)
START = END - timedelta(days=1)


def _vec(*rows):
    return {"resultType": "vector", "result": [{"metric": m, "value": [0, str(v)]} for m, v in rows]}


@pytest.fixture
def fake_prom(monkeypatch):
    """Answers by query shape; records every expression sent."""
    seen: list[str] = []
    link = {"instance": "core-01", "ifName": "100GE1/0/1", "ifAlias": "uplink-to-wan-01"}

    async def query(expr, time=None, **kw):
        seen.append(expr)
        if "ALERTS" in expr and "count by (alertname" in expr:
            return _vec(({"alertname": "NetworkInterfaceDown", "severity": "critical"}, 2),
                        ({"alertname": "NetworkInterfaceDown", "severity": "warning"}, 1),
                        ({"alertname": "HighCpu", "severity": "info"}, 4))
        if "ALERTS" in expr:
            return _vec(({"instance": "core-01"}, 3))
        if "topk" in expr and "max_over_time" in expr:
            return _vec((link, 0.97))
        if "avg_over_time((" in expr:
            return _vec((link, 0.41))
        if "ifInErrors" in expr:
            return _vec((link, 120))
        if "ifInDiscards" in expr:
            return _vec()
        if "probe_success" in expr:
            return _vec(({"instance": "core-01"}, 1), ({"instance": "acc-06"}, 0.9))
        if "up{" in expr:
            return _vec(({"instance": "core-01"}, 1), ({"instance": "acc-06"}, 0.76))
        return _vec()

    async def query_range(expr, start, end, step, **kw):
        seen.append(expr)
        return {"result": [{"values": [[1, "0"], [2, "3"]]}]}

    async def am_alerts(**kw):
        return [{"labels": {"severity": "critical"}}]

    monkeypatch.setattr(prom_client, "query", query)
    monkeypatch.setattr(prom_client, "query_range", query_range)
    monkeypatch.setattr(alertmanager_client, "alerts", am_alerts)
    report_agg.register_capacity_provider(None)
    return seen


@pytest.mark.asyncio
async def test_sections_from_prometheus(fake_prom):
    a = await report_agg.alerts_overview(START, END)
    # D4: anything that is not critical counts as warning.
    assert a["severity"] == {"critical": 2, "warning": 5} and a["firing_now"] == {"critical": 1, "warning": 0}
    assert {"alertname": "NetworkInterfaceDown", "count": 3, "severity": "critical"} in a["top_alerts"]
    links = (await report_agg.top_links(START, END))["links"]
    assert links == [{"instance": "core-01", "ifName": "100GE1/0/1", "ifAlias": "uplink-to-wan-01",
                      "peak": 0.97, "avg": 0.41}]
    assert any("[86400s:300s]" in q and "ifHCInOctets" in q for q in fake_prom)
    av = await report_agg.device_availability(START, END)
    assert av["devices"] == 2 and av["worst"][0]["instance"] == "acc-06"
    er = await report_agg.interface_errors(START, END)
    assert er["errors"][0]["count"] == 120 and er["discards"] == []


@pytest.mark.asyncio
async def test_a_failed_source_degrades_only_its_section(fake_prom, monkeypatch):
    async def down(*a, **kw):
        raise prom_client.SourceUnreachable("prometheus: connect timeout")

    monkeypatch.setattr(prom_client, "query", down)
    links = await report_agg.top_links(START, END)
    assert links["links"] == [] and "connect timeout" in links["degraded"]


@pytest.mark.asyncio
async def test_capacity_without_license_is_a_ranking_with_no_forecast(fake_prom, monkeypatch):
    """D30: no capacity_forecast → current utilization ranking only, never an extrapolation."""
    from backend import feature_unlock

    called = []

    async def mine(start, end):
        called.append((start, end))
        return {"method": "forecast", "links": [{"instance": "x", "predicted": 0.99}]}

    report_agg.register_capacity_provider(mine)
    try:
        monkeypatch.setattr(feature_unlock, "entitled", lambda f: False)
        cap = await report_agg.capacity_risk(START, END)
        assert cap["method"] == "utilization" and cap["needs_license"] is True and called == []
        assert not any("predict_linear" in q or "deriv" in q for q in fake_prom)
        monkeypatch.setattr(feature_unlock, "entitled", lambda f: True)
        cap = await report_agg.capacity_risk(START, END)  # backfills too: the provider evaluates at END
        assert cap["method"] == "forecast" and cap["needs_license"] is False and called == [(START, END)]
        assert cap["links"][0]["instance"] == "x" and cap["firewalls"] == [] and cap["degraded"] is None
    finally:
        report_agg.register_capacity_provider(None)
    assert not hasattr(report_agg, "_capacity_promql")  # the old 7-day default is gone


@pytest.mark.parametrize("days, horizon", [
    (1, 7), (7, 30), (30, 90),          # D37: daily / weekly / monthly
    (2 / 24, 7), (2, 7), (4, 30), (14, 30), (20, 90), (365, 90),  # custom: nearest tier
])
def test_capacity_horizon_follows_report_period(days, horizon):
    assert report_agg.capacity_horizon_days(END - timedelta(days=days), END) == horizon


@pytest.mark.asyncio
async def test_generate_custom_range_and_markdown(fake_prom, monkeypatch):
    monkeypatch.delenv("RST_DB_URL", raising=False)
    r = await reports.generate("daily", start=START, end=END)
    assert r["label"] == "2026-10-04 00:00 → 2026-10-05 00:00"
    assert "core-01" in r["markdown"] and "97.0%" in r["markdown"]
    assert r["degraded"] == []
    with pytest.raises(ValueError):
        await reports.generate("daily", start=END, end=START)


@pytest.mark.asyncio
async def test_archive_round_trip_and_export(pg, fake_prom, monkeypatch):
    from backend import license_state, main

    monkeypatch.setattr(license_state, "premium_entitled", lambda f: False)  # reports are free
    r = await reports.generate("weekly", end=END)
    rid = await reports.save(r, created_by="alice")
    listed = await reports.list_archived()
    assert [x["id"] for x in listed] == [rid] and "markdown" not in listed[0]
    got = await reports.get_archived(rid)
    assert got["markdown"] == r["markdown"] and got["created_by"] == "alice"

    client = TestClient(main.app)
    md = client.get(f"/api/reports/{rid}/export")
    assert md.status_code == 200 and md.text == r["markdown"]
    assert 'filename="network-report-weekly-' in md.headers["content-disposition"]
    js = client.get(f"/api/reports/{rid}/export?format=json")
    assert js.json()["summary"]["links"]["links"][0]["ifAlias"] == "uplink-to-wan-01"
    assert client.get("/api/reports/999999").status_code == 404
