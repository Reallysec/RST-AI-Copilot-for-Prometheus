# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network features — pure logic (no Prometheus, no database)."""
from __future__ import annotations

import csv
from pathlib import Path

from backend.network import coverage, discovery, export, noise, posture, vendors
from backend.platform_ops import prom_checks

LAB_CSV = Path(__file__).resolve().parents[3] / "lab" / "inventory.csv"


def _s(value, **labels):
    return {"metric": labels, "value": [0, str(value)]}


# ── vendors ──────────────────────────────────────────────────────────


def test_longest_prefix_wins_early_h3c_under_huawei():
    assert vendors.identify_vendor("1.3.6.1.4.1.2011.10.1.2")["id"] == "h3c"
    assert vendors.identify_vendor("1.3.6.1.4.1.2011.2.239.40")["id"] == "huawei"


def test_prefix_matches_on_arc_boundary_only():
    assert vendors.identify_vendor("1.3.6.1.4.1.9.1.2494")["id"] == "cisco"
    assert vendors.identify_vendor("1.3.6.1.4.1.90.1")["id"] == "generic"
    assert vendors.identify_vendor(".1.3.6.1.4.1.9")["id"] == "cisco"
    assert vendors.identify_vendor("")["id"] == "generic"


def test_every_lab_inventory_oid_identifies_as_its_vendor():
    rows = [r for r in csv.DictReader(LAB_CSV.open(encoding="utf-8")) if r["sys_object_id"]]
    assert len(rows) == 30
    wrong = {r["hostname"]: vendors.identify_vendor(r["sys_object_id"])["id"]
             for r in rows if vendors.identify_vendor(r["sys_object_id"])["id"] != r["vendor"]}
    assert wrong == {}


def test_model_and_role_guesses():
    assert vendors.guess_model("VRP (R) software\r\nCopyright\r\nHUAWEI CE12804") == "CE12804"
    assert vendors.guess_model("FortiGate-600F v7.2.8,build1639") == "FortiGate-600F"
    assert vendors.guess_model("H3C Comware Platform Software\r\nCopyright\r\nH3C SecPath F1000-AI-55") == \
        "SecPath F1000-AI-55"
    assert vendors.guess_model("Juniper Networks, Inc. srx1500 internet router, kernel JUNOS") == "SRX1500"
    assert vendors.guess_model("ZXR10 5960-52TM-HD, ZTE ZXR10 Software") == "ZXR10 5960-52TM-HD"
    assert vendors.guess_model("") == ""
    assert vendors.guess_role("core-01") == "core"
    assert vendors.guess_role("bj-agg-03") == "aggregation"
    assert vendors.guess_role("anything", "fortinet") == "firewall"
    assert vendors.guess_site("DC1 / Row B") == "dc1"


# ── discovery ────────────────────────────────────────────────────────


def test_build_devices_vendor_from_oid_not_label():
    up = [_s(1, instance="sw1", job="snmp", vendor="cisco", role="core", site="dc9")]
    system = [
        {"metric": {"__name__": "sysObjectID", "instance": "sw1", "sysObjectID": "1.3.6.1.4.1.2011.2.1"}},
        {"metric": {"__name__": "sysDescr", "instance": "sw1", "sysDescr": "x\nHUAWEI S5735"}},
        {"metric": {"__name__": "sysName", "instance": "sw1", "sysName": "sw1.corp"}},
    ]
    [d] = discovery.build_devices(up, system)
    assert (d["vendor"], d["model"], d["role"], d["site"], d["hostname"]) == \
        ("huawei", "S5735", "core", "dc9", "sw1.corp")
    assert discovery.summarize([d])["label_mismatch"] == [
        {"instance": "sw1", "identified": "huawei", "label": "cisco"}]


def test_build_interfaces_merges_three_vectors():
    lab = {"instance": "sw1", "ifIndex": "3", "ifName": "Gi0/3", "ifAlias": "uplink"}
    out = discovery.build_interfaces([_s(1, **lab)], [_s(1, **lab)], [_s(1000, **lab)])
    assert out == {"sw1": [{"if_index": "3", "if_name": "Gi0/3", "if_alias": "uplink",
                            "oper_status": 1, "admin_status": 1, "speed_mbps": 1000.0}]}


# ── export ───────────────────────────────────────────────────────────


def test_export_format_and_escaping():
    text = export.render(
        [{"instance": "fw-01", "max_sessions": 12000000}],
        [{"instance": "sw1", "if_index": "8", "if_name": 'Gi"0\\1', "policy": "critical"}],
        [{"instance": "fw-01", "ha_configured": True}, {"instance": "sw1", "ha_configured": False}],
    )
    assert 'rst_firewall_session_capacity{instance="fw-01"} 12000000' in text
    assert 'rst_interface_policy{instance="sw1",ifIndex="8",ifName="Gi\\"0\\\\1",policy="critical"} 1' in text
    assert 'rst_device_ha_configured{instance="fw-01"} 1' in text
    assert 'rst_device_ha_configured{instance="sw1"} 0' in text
    assert text.count("# TYPE") == 3 and text.endswith("\n")


# ── posture ──────────────────────────────────────────────────────────


def test_availability_and_links():
    a = posture.availability([_s(1, instance="a"), _s(0, instance="b")])
    assert a == {"total": 2, "up": 1, "down": ["b"], "ratio": 0.5}
    lk = posture.links([_s(1, instance="a", ifName="x"), _s(2, instance="a", ifName="y")])
    assert lk["up"] == 1 and lk["down"][0]["ifName"] == "y"
    c = posture.alert_counts([{"labels": {"severity": "critical", "alertname": "A"}},
                              {"labels": {"severity": "warning", "alertname": "A"}},
                              {"labels": {"alertname": "B"}}])
    assert (c["critical"], c["warning"], c["other"]) == (1, 1, 1)


def test_posture_mtt_overall_and_by_severity(monkeypatch):
    calls = []

    def fake(since, until, by=None):
        calls.append(by)
        if by:
            return {"groups": [{"key": "critical", "mtta_seconds": 60.0}]}
        return {"mtta_seconds": 120.0, "mttr_seconds": 600.0, "total": 3, "acked": 2, "resolved": 1}

    monkeypatch.setattr(posture.alert_metrics, "mtta_mttr", fake)
    m = posture.mtt(24)
    assert calls == [None, "severity"]
    assert m["window_hours"] == 24 and m["mtta_seconds"] == 120.0
    assert m["by_severity"][0]["key"] == "critical"

    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(posture.alert_metrics, "mtta_mttr", boom)
    assert posture.mtt(24) == {"error": "db down"}


# ── coverage ─────────────────────────────────────────────────────────


def _dev(inst, monitored=True):
    return {"instance": inst, "monitored": monitored, "vendor": "", "model": "", "site": "", "owner": ""}


def test_not_collected_severity_follows_inventory_flag():
    assert coverage.not_collected([_dev("acc-11", False)], {"x"})["verdict"] == "warn"
    assert coverage.not_collected([_dev("acc-11", True)], {"x"})["verdict"] == "fail"
    assert coverage.not_collected([_dev("x")], {"x"})["count"] == 0
    assert coverage.not_collected([_dev("x"), _dev("y")], {"x"})["devices"] == 2
    assert coverage.not_in_inventory([_dev("x")], {"x", "y"})["items"] == [{"instance": "y"}]


def test_key_interface_rules_d1_undescribed_critical_needs_policy_aware_rule():
    rules = [{"name": "Down", "query": 'ifOperStatus{ifAlias!=""} == 2'},
             {"name": "Bw", "query": "rate(ifHCInOctets[5m])"},
             {"name": "Err", "query": "rate(ifInErrors[5m])"}]
    described = {"instance": "a", "ifIndex": "1", "ifName": "x", "ifAlias": "up", "policy": "default"}
    bare = {"instance": "a", "ifIndex": "2", "ifName": "y", "ifAlias": "", "policy": "critical"}
    r = coverage.key_interface_rules(rules, [described, bare])
    assert [(i["ifIndex"], i["category"]) for i in r["items"]] == [("2", "down")]
    rules[0]["query"] += " or on(instance, ifIndex) rst_interface_policy"
    assert coverage.key_interface_rules(rules, [described, bare])["count"] == 0
    assert coverage.key_interface_rules([], [described])["missing_by_category"] == \
        {"down": 1, "utilization": 1, "errors": 1}


def test_rule_quality_flags():
    good = {"type": "alerting", "name": "G", "duration": 120, "labels": {"severity": "critical"},
            "annotations": {"runbook": "x"}}
    bad = {"type": "alerting", "name": "B", "duration": 0, "labels": {"v": "{{ $value }}"},
           "annotations": {}, "health": "err", "lastError": "boom"}
    r = coverage.rule_quality([good, bad])
    assert r["count"] == 1
    assert r["items"][0]["problems"] == ["no_for", "no_runbook", "bad_severity",
                                         "high_cardinality_label", "eval_error"]


def test_snmp_failures_down_outranks_flaky_and_slow():
    r = coverage.snmp_failures([_s(0, instance="a"), _s(1, instance="b")],
                               [_s(0.2, instance="a"), _s(0.1, instance="c")],
                               [_s(9.5, instance="d")])
    assert [(i["instance"], i["kind"]) for i in r["items"]] == [("a", "down"), ("c", "flaky"), ("d", "slow")]
    assert r["verdict"] == "fail"


# ── noise ────────────────────────────────────────────────────────────


def test_flapping_items_and_link_pairing():
    vec = [_s(6, instance="acc-03", ifIndex="1", ifName="Te1/1/49", ifAlias="uplink-to-agg-02"),
           _s(5, instance="agg-02", ifIndex="3", ifName="HGE1/0/3", ifAlias="downlink-to-acc-03")]
    items = noise.flapping_items(vec, {("acc-03", "1"): "critical"})
    assert items[0]["changes"] == 6 and items[0]["policy"] == "critical"
    lldp = [{"metric": {"instance": "acc-03", "lldpRemLocalPortNum": "1", "lldpRemSysName": "agg-02"}},
            {"metric": {"instance": "agg-02", "lldpRemLocalPortNum": "3", "lldpRemSysName": "acc-03"}}]
    paired = noise.pair_links(items, lldp)
    assert paired[0]["link"] == paired[1]["link"] == "acc-03 - agg-02"
    assert noise.flap_expr("10m", 'x"y') == 'changes(ifOperStatus{job=~"snmp.*",instance="x\\"y"}[10m]) >= 3'


def test_duplicates_and_inhibit_suggestions():
    alerts = [
        {"labels": {"alertname": "NetworkDeviceUnreachable", "instance": "a"}},
        {"labels": {"alertname": "NetworkDeviceCpuHigh", "instance": "a"}},
        {"labels": {"alertname": "NetworkInterfaceDown", "instance": "b", "ifIndex": "1"}},
        {"labels": {"alertname": "NetworkInterfaceDown", "instance": "b", "ifIndex": "2"}},
        {"labels": {"alertname": "NetworkInterfaceDown", "instance": "c", "ifIndex": "1"}},
    ]
    d = noise.duplicates(alerts)
    assert {"kind": "same_device", "alertname": "NetworkInterfaceDown", "instance": "b",
            "count": 2, "group_by": ["alertname", "instance"]} in d
    am_cfg = {"inhibit_rules": [{"source_matchers": ['alertname="SnmpScrapeFailed"'], "equal": ["instance"]}]}
    s = {x["id"]: x for x in noise.inhibit_suggestions(alerts, am_cfg)}
    assert s["unreachable_mutes_device"]["would_suppress_now"] == 1
    assert s["snmp_failed_mutes_snmp_symptoms"]["configured"] is True
    assert "inhibit_rules" in s["down_mutes_interface_symptoms"]["snippet"]


# ── platform self-check ──────────────────────────────────────────────


def test_prom_check_verdicts():
    assert prom_checks.judge_tsdb({"headStats": {"numSeries": 3_000_000}})[0]["verdict"] == "warn"
    card = prom_checks.judge_tsdb({"headStats": {"numSeries": 10},
                                   "seriesCountByMetricName": [{"name": "m", "value": 200_000}]})[1]
    assert card["verdict"] == "warn"
    rules = {"groups": [{"name": "g", "interval": 30, "evaluationTime": 40,
                         "rules": [{"name": "r", "health": "err", "lastError": "x"}]}]}
    assert prom_checks.judge_rules(rules)["verdict"] == "fail"
    t = {"activeTargets": [{"labels": {"job": "snmp", "instance": "a"}, "health": "down"},
                           *({"labels": {"job": "snmp", "instance": str(i)}, "health": "up"} for i in range(9))]}
    assert prom_checks.judge_targets(t)["verdict"] == "warn"
    t["activeTargets"][1]["health"] = "down"
    assert prom_checks.judge_targets(t)["verdict"] == "fail"  # 20%
    assert prom_checks.judge_am({"cluster": {"status": "settling"}})["verdict"] == "warn"
    assert prom_checks.judge_delivery({"activeAlertmanagers": []}, None)["verdict"] == "fail"
    assert prom_checks.judge_delivery({"activeAlertmanagers": [{"url": "u"}]}, 0.0)["verdict"] == "ok"
