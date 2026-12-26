# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The always-run evidence for an alert follows the labels it carries: interface, optic port, BGP peer."""
import asyncio

from backend import investigate
from backend.investigate import evidence_queries, history_queries


def _fa(**labels):
    return {"labels": {"instance": "agg-03", **labels}, "annotations": {}, "expr": None}


def test_interface_alert_also_fetches_the_ports_optic():
    q = evidence_queries(_fa(alertname="NetworkInterfaceErrorRateHigh", ifName="HGE1/0/1"))
    assert 'rate(ifInErrors{instance="agg-03", ifName="HGE1/0/1"}[5m])' in q
    assert 'network:transceiver_rx_power:dbm{instance="agg-03", port="HGE1/0/1"}' in q
    # the slope leaves out no-light readings, or a port that just lost light reads as -35 dB/h
    assert 'deriv((network:transceiver_rx_power:dbm{instance="agg-03", port="HGE1/0/1"} > -30)[1h:1m]) * 3600' in q


def test_transceiver_alert_fetches_power_and_threshold():
    q = evidence_queries(_fa(alertname="NetworkTransceiverRxPowerLow", port="Te1/1/49"))
    assert 'network:transceiver_rx_power_low_warn:dbm{instance="agg-03", port="Te1/1/49"}' in q
    assert not any("ifOperStatus{instance=\"agg-03\", " in x for x in q)  # no interface label on this alert


def test_bgp_alert_fetches_the_peer():
    q = evidence_queries(_fa(alertname="NetworkBgpSessionFlapping", bgpPeerRemoteAddr="10.255.6.1"))
    assert 'increase(bgpPeerFsmEstablishedTransitions{instance="agg-03", bgpPeerRemoteAddr="10.255.6.1"}[1h])' in q
    assert not any("transceiver" in x for x in q)


def test_device_alert_stays_device_level():
    q = evidence_queries(_fa(alertname="NetworkDeviceCpuHigh"))
    assert not any("transceiver" in x or "bgpPeer" in x for x in q)


def test_port_alert_fetches_the_ports_history():
    h = history_queries(_fa(alertname="NetworkInterfaceDown", ifName="HGE1/0/1"))
    assert h == ['network:transceiver_rx_power:dbm{instance="agg-03", port="HGE1/0/1"} > -30',
                 'rate(ifInErrors{instance="agg-03", ifName="HGE1/0/1"}[5m])']


def test_device_and_bgp_alerts_have_no_port_history():
    assert history_queries(_fa(alertname="NetworkDeviceCpuHigh")) == []
    assert history_queries(_fa(alertname="NetworkBgpSessionDown", bgpPeerRemoteAddr="10.255.6.1")) == []


def test_history_runs_as_a_range_reaching_back_before_the_alert(monkeypatch):
    calls = {"range": [], "instant": []}

    async def query(expr):
        calls["instant"].append(expr)
        return {"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]}

    async def query_range(expr, start, end, step):
        calls["range"].append((expr, end - start))
        return {"resultType": "matrix", "result": [{"metric": {}, "values": [[start, "-2.4"], [end, "-15.3"]]}]}

    monkeypatch.setattr(investigate.prom_client, "query", query)
    monkeypatch.setattr(investigate.prom_client, "query_range", query_range)
    fa = {**_fa(alertname="NetworkInterfaceDown", ifName="HGE1/0/1"), "startsAt": "2026-10-13T13:53:12Z"}
    ev = asyncio.run(investigate.run_evidence(fa, 30))
    ranged = dict(calls["range"])
    rx = 'network:transceiver_rx_power:dbm{instance="agg-03", port="HGE1/0/1"} > -30'
    assert rx in ranged and ranged[rx] >= investigate.HISTORY_MINUTES * 60
    assert rx not in calls["instant"]
    hist = next(e for e in ev if e["query"] == rx)["result"][0]
    assert (hist["min"], hist["max"]) == (-15.3, -2.4)


def test_history_of_a_long_open_alert_keeps_a_fine_step(monkeypatch):
    # An alert open for days: the history must still end with the alert window, so the step
    # stays at minutes and the fade before the drop is visible.
    calls = []

    async def query(expr):
        return {"resultType": "vector", "result": []}

    async def query_range(expr, start, end, step):
        calls.append((expr, start, end, step))
        return {"resultType": "matrix", "result": []}

    monkeypatch.setattr(investigate.prom_client, "query", query)
    monkeypatch.setattr(investigate.prom_client, "query_range", query_range)
    fa = {**_fa(alertname="NetworkInterfaceDown", ifName="HGE1/0/1"), "startsAt": "2026-10-13T13:53:12Z"}
    asyncio.run(investigate.run_evidence(fa, 30))
    rx = 'network:transceiver_rx_power:dbm{instance="agg-03", port="HGE1/0/1"} > -30'
    _, start, end, step = next(c for c in calls if c[0] == rx)
    starts = investigate._parse_ts(fa["startsAt"])
    assert start == starts - investigate.HISTORY_MINUTES * 60
    assert end == starts + 30 * 60
    assert step <= 120
