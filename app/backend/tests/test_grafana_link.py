# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""grafana_link: Explore deep links."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from backend import grafana_link


def _left(url: str) -> dict:
    q = parse_qs(urlparse(url).query)
    return json.loads(q["left"][0])


def test_unconfigured_returns_none(monkeypatch):
    monkeypatch.delenv("GRAFANA_URL", raising=False)
    assert grafana_link.explore_url("up") is None
    assert grafana_link.enabled() is False


def test_explore_link_shape(monkeypatch):
    monkeypatch.setenv("GRAFANA_URL", "https://grafana.corp/")
    monkeypatch.delenv("GRAFANA_DATASOURCE_UID", raising=False)
    url = grafana_link.explore_url('rate(ifHCInOctets{instance="core-sw-01"}[5m]) * 8')
    assert url.startswith("https://grafana.corp/explore?orgId=1&left=")
    left = _left(url)
    assert left["datasource"] == "prometheus"
    assert left["queries"][0]["expr"] == 'rate(ifHCInOctets{instance="core-sw-01"}[5m]) * 8'
    assert left["range"] == {"from": "now-1h", "to": "now"}
    assert " " not in url  # fully encoded


def test_epoch_range_multiple_queries_and_uid(monkeypatch):
    monkeypatch.setenv("GRAFANA_URL", "http://g:3000")
    monkeypatch.setenv("GRAFANA_DATASOURCE_UID", "prom-main")
    url = grafana_link.explore_url(["up", "ifOperStatus"], start=1700000000, end=1700003600.5)
    left = _left(url)
    assert [q["refId"] for q in left["queries"]] == ["A", "B"]
    assert left["queries"][1]["datasource"] == {"type": "prometheus", "uid": "prom-main"}
    assert left["range"] == {"from": "1700000000000", "to": "1700003600500"}
