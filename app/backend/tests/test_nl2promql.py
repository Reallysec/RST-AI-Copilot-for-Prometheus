# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""NL→PromQL core: query object validation, metric extraction, validate→repair
loop, honest confidence, heuristic fallback, write-request guard, masking."""
from __future__ import annotations

import asyncio

import pytest

from backend import llm, metric_dict, validator
from backend.field_masking import LabelMasker


# ───────────────────────────── validator ─────────────────────────────


def test_normalize_instant_and_range():
    assert validator.normalize_promql({"expr": " up "}) == {"expr": "up", "type": "instant"}
    q = validator.normalize_promql({"expr": "up", "type": "range", "start": "now-1h", "end": "now",
                                    "step": "30s"})
    assert q["step"] == "30s" and q["start"] == "now-1h"


def test_range_step_is_raised_to_fit_point_limit():
    q = validator.normalize_promql({"expr": "up", "type": "range", "start": "now-30d", "step": "1s"},
                                   now=1_000_000_000)
    assert validator.parse_duration_s(q["step"]) >= 30 * 86400 / 11000


@pytest.mark.parametrize("bad", [{}, {"expr": ""}, {"expr": "up", "type": "x"},
                                 {"expr": "up", "type": "range", "start": "now", "end": "now-1h"},
                                 {"expr": "up", "type": "range", "start": "now-400d"}])
def test_normalize_rejects(bad):
    with pytest.raises(ValueError):
        validator.normalize_promql(bad)


@pytest.mark.parametrize("q,write", [
    ("删除 core-01 的所有指标", True), ("帮我重启 fw-01", True), ("关闭 GE1/0/1", True),
    ("shutdown interface Gi0/1 on acc-01", True), ("silence the alert", True),
    ("关闭的接口有哪些", False), ("drops on core-01", False), ("core-01 入向带宽", False),
    ("修改过的接口描述", False),
])
def test_write_intent_guard(q, write):
    assert validator.looks_like_write_request(q) is write


# ───────────────────────────── metric names ─────────────────────────────


def test_metric_names_ignore_functions_labels_and_grouping():
    expr = ('topk(10, sum by (instance, ifName) (rate(ifHCInOctets{role="core", ifAlias=~"up.*"}[5m])) * 8 '
            '/ on(instance, ifIndex) group_left() (ifHighSpeed * 1e6 > 0))')
    assert llm.metric_names(expr) == {"ifHCInOctets", "ifHighSpeed"}
    assert llm.metric_names("network:device_cpu_usage:max_percent > 85") == {
        "network:device_cpu_usage:max_percent"}


def test_add_selector_narrows_every_metric():
    out = llm._add_selector("rate(ifHCInOctets[5m]) * 8 / (ifHighSpeed * 1e6 > 0)", 'instance="core-01"')
    assert out == 'rate(ifHCInOctets{instance="core-01"}[5m]) * 8 / (ifHighSpeed{instance="core-01"} * 1e6 > 0)'
    assert llm._add_selector('up{job="snmp"} == 0', 'instance="a"') == 'up{job="snmp", instance="a"} == 0'


# ───────────────────────────── parse ─────────────────────────────


def test_parse_recovers_missing_brace_and_lifts_contract_keys():
    raw = '{"query":{"expr":"up","explanation":"x","confidence":"high"'
    p = llm.lift_contract_keys(llm.parse_json(raw), "query")
    assert p["query"] == {"expr": "up"} and p["confidence"] == "high"


def test_coerce_query_accepts_string_and_refusal():
    assert llm.coerce_query("up") == {"expr": "up", "type": "instant"}
    assert llm.coerce_query(None) is None
    assert llm.coerce_query({"expr": ""}) is None


# ───────────────────────────── validate → repair ─────────────────────────────


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Msg(content)


class _Resp:
    def __init__(self, content):
        self.choices = [_Choice(content)]


class _Router:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def chat_completion(self, **kw):
        self.calls.append(kw)
        return _Resp(self.replies.pop(0)), None


def _stub_validation(monkeypatch, verdicts: dict[str, dict]):
    async def validate_query(q, masker=None):
        return {"ok": True, "error": None, "unverified": False, "missing_metrics": [],
                **verdicts.get(q["expr"], {})}
    monkeypatch.setattr(llm, "validate_query", validate_query)
    monkeypatch.setattr(llm, "llm_available", lambda: True)


def test_repair_loop_fixes_a_bad_expression(monkeypatch):
    _stub_validation(monkeypatch, {"rate(ifHCInOctets)": {"ok": False, "error": "expected range vector"}})
    router = _Router(['{"query":{"expr":"rate(ifHCInOctets[5m])"},"confidence":"high"}'])
    monkeypatch.setattr(llm, "get_router", lambda: router)
    out = asyncio.run(llm.validate_and_repair({"expr": "rate(ifHCInOctets)", "type": "instant"},
                                              [{"role": "user", "content": "q"}]))
    assert out["query"]["expr"] == "rate(ifHCInOctets[5m])" and out["repaired"] == 1
    # the model was shown its own expression and Prometheus' error
    assert "expected range vector" in router.calls[0]["messages"][-1]["content"]
    conf, reason = llm.honest_confidence("high", None, out)
    assert conf == "medium" and "修正" in reason


def test_repair_gives_up_after_max_and_confidence_is_low(monkeypatch):
    monkeypatch.setenv("RST_PROMQL_MAX_REPAIRS", "2")
    _stub_validation(monkeypatch, {"bad": {"ok": False, "error": "parse error"},
                                   "bad2": {"ok": False, "error": "parse error"}})
    router = _Router(['{"query":{"expr":"bad2"}}', '{"query":{"expr":"bad2"}}'])
    monkeypatch.setattr(llm, "get_router", lambda: router)
    out = asyncio.run(llm.validate_and_repair({"expr": "bad", "type": "instant"}, []))
    assert out["repaired"] == 2 and not out["validation"]["ok"]
    assert llm.honest_confidence("high", None, out)[0] == "low"


def test_missing_metric_triggers_repair_and_low_confidence(monkeypatch):
    monkeypatch.setenv("RST_PROMQL_MAX_REPAIRS", "0")
    _stub_validation(monkeypatch, {"madeUpMetric": {"missing_metrics": ["madeUpMetric"]}})
    out = asyncio.run(llm.validate_and_repair({"expr": "madeUpMetric", "type": "instant"}, []))
    conf, reason = llm.honest_confidence("high", None, out)
    assert conf == "low" and "madeUpMetric" in reason


def test_empty_selector_is_reported_and_lowers_confidence(monkeypatch):
    async def query(expr, **kw):
        # only the anchored-looking regex matches nothing
        return {"result": [] if '"(?i)uplink"' in expr else [{"metric": {}, "value": [0, "3"]}]}

    monkeypatch.setattr(llm.prom_client, "query", query)
    expr = 'rate(ifHCInOctets{ifAlias=~"(?i)uplink"}[5m]) / ifHighSpeed{role="core"} + absent_metric{a="b"}'
    out = asyncio.run(llm.empty_selectors(expr, {"ifHCInOctets", "ifHighSpeed"}))
    assert out == ['ifHCInOctets{ifAlias=~"(?i)uplink"}']
    vr = {"validation": {"ok": True, "error": None, "unverified": False, "missing_metrics": [],
                         "empty_selectors": out}, "repaired": 0}
    conf, reason = llm.honest_confidence("high", None, vr)
    assert conf == "low" and "uplink" in reason


def test_empty_branches_of_a_vendor_or_chain_are_not_reported(monkeypatch):
    async def query(expr, **kw):
        hit = 'hwEntityCpuUsage{instance="core-01"}' in expr
        return {"result": [{"metric": {}, "value": [0, "40"]}] if hit else []}

    monkeypatch.setattr(llm.prom_client, "query", query)
    present = {"cpmCPUTotal5minRev", "hwEntityCpuUsage"}
    chain = ('max by (instance) (cpmCPUTotal5minRev{instance="core-01"}) '
             'or max by (instance) (hwEntityCpuUsage{instance="core-01"})')
    assert asyncio.run(llm.empty_selectors(chain, present)) == []
    # a chain where nothing matches is still reported
    out = asyncio.run(llm.empty_selectors(chain.replace("core-01", "core-99"), present))
    assert len(out) == 2


def test_empty_selector_repair_stops_when_model_keeps_expression(monkeypatch):
    monkeypatch.setenv("RST_PROMQL_MAX_REPAIRS", "2")
    _stub_validation(monkeypatch, {'up{instance="acc-11"}': {"empty_selectors": ['up{instance="acc-11"}']}})
    router = _Router(['{"query":{"expr":"up{instance=\\"acc-11\\"}"},"confidence":"low"}'])
    monkeypatch.setattr(llm, "get_router", lambda: router)
    out = asyncio.run(llm.validate_and_repair({"expr": 'up{instance="acc-11"}', "type": "instant"}, []))
    assert len(router.calls) == 1 and out["query"]["expr"] == 'up{instance="acc-11"}'
    assert "全匹配" in router.calls[0]["messages"][-1]["content"]


def test_parse_json_repairs_spaced_escape():
    raw = '{"query":{"expr":"rate(ifHCInOctets{ifName=~\\ "Eth-Trunk.*\\"}[5m])"},"confidence":"medium"}'
    assert llm.parse_json(raw)["query"]["expr"] == 'rate(ifHCInOctets{ifName=~"Eth-Trunk.*"}[5m])'


def test_unverified_caps_confidence_at_medium():
    vr = {"validation": {"ok": True, "error": None, "unverified": True, "missing_metrics": []}, "repaired": 0}
    assert llm.honest_confidence("high", None, vr)[0] == "medium"


def test_generate_without_llm_uses_dictionary_heuristic(monkeypatch):
    async def present():
        return {"ifHCInOctets", "ifHighSpeed", "up"}

    async def label_values(name, **kw):
        return ["core-01", "core-02"]

    async def valid(expr, **kw):
        return {"ok": True, "error": None, "unverified": False, "formatted": None}

    monkeypatch.setattr(llm, "llm_available", lambda: False)
    monkeypatch.setattr(metric_dict, "present_metric_names", present)
    monkeypatch.setattr(llm.prom_client, "label_values", label_values)
    monkeypatch.setattr(llm.prom_client, "validate", valid)
    out = asyncio.run(llm.generate_promql("core-01 最近 1 小时入向带宽趋势"))
    assert out["provider"] == "heuristic" and out["confidence"] == "low"
    assert 'ifHCInOctets{instance="core-01"}' in out["query"]["expr"]
    assert out["query"]["type"] == "range"


def test_heuristic_named_metric_is_not_the_fault_example(monkeypatch):
    """The first dictionary example for `up` is "SNMP scrape failed".
    Asking to see the metric must not run that selector."""
    async def present():
        return {"up", "ifHCInOctets"}

    async def label_values(name, **kw):
        return []

    monkeypatch.setattr(metric_dict, "present_metric_names", present)
    monkeypatch.setattr(llm.prom_client, "label_values", label_values)
    shown = asyncio.run(llm.heuristic_query("show the up metric"))
    assert shown["expr"] == "up"
    # "devices" and "the" also occur in the fault example's description.
    # They are not a reason to run that selector.
    named = asyncio.run(llm.heuristic_query("show the up metric for devices"))
    assert named["expr"] == "up"
    failed = asyncio.run(llm.heuristic_query("Devices failing SNMP collection"))
    assert failed["expr"] == 'up{job="snmp"} == 0'


def test_heuristic_resource_query_covers_every_vendor_with_data(monkeypatch):
    """16 vendor CPU metrics in the dictionary; a cap of 6 dropped Huawei, so
    "core-01 CPU" (a Huawei box in the lab) came back empty (found by e2e)."""
    cpu = {e["name"] for e in metric_dict.entries() if "Cpu" in e["name"] or "CPU" in e["name"]}

    async def present():
        return cpu

    async def label_values(name, **kw):
        return ["core-01"]

    monkeypatch.setattr(metric_dict, "present_metric_names", present)
    monkeypatch.setattr(llm.prom_client, "label_values", label_values)
    q = asyncio.run(llm.heuristic_query("core-01 最近 1 小时 CPU 利用率"))
    assert 'hwEntityCpuUsage{instance="core-01"}' in q["expr"]
    assert "zxr10SystemCpuUtility5m" in q["expr"] and "Threshold" not in q["expr"]


# ───────────────────────────── metric dictionary ─────────────────────────────


def test_dictionary_loads_and_relevance_prefers_topic_and_vendor():
    assert len(metric_dict.entries()) > 100
    names = [e["name"] for e in metric_dict.relevant("华为交换机 CPU 利用率", limit=10)]
    assert any("Cpu" in n or "cpu" in n for n in names[:5])
    assert metric_dict.identify_vendor("1.3.6.1.4.1.2011.10.1.2") == "h3c"  # longest prefix wins
    assert metric_dict.identify_vendor("1.3.6.1.4.1.2011.2.23") == "huawei"
    assert metric_dict.identify_vendor("1.3.6.1.4.1.99999") == "generic"


def test_prompt_context_demotes_metrics_without_data(monkeypatch):
    async def present():
        return {"ifHCInOctets"}

    async def lv():
        return ""

    monkeypatch.setattr(metric_dict, "present_metric_names", present)
    monkeypatch.setattr(metric_dict, "label_values_block", lv)
    ctx = asyncio.run(metric_dict.prompt_context("接口入向带宽利用率"))
    assert "ifHCInOctets" in ctx["metrics"] and "公共标签约定" in ctx["text"]
    assert "ifHCOutOctets" not in ctx["metrics"]  # no data here → not offered


# ───────────────────────────── label masking ─────────────────────────────


def test_label_masker_aliases_hosts_everywhere_and_reverses(monkeypatch):
    m = LabelMasker("cloud")
    labels = {"instance": "core-01", "ifAlias": "uplink-to-core-01 via 10.1.2.3",
              "target": "10.20.30.40:161", "user": "alice", "role": "core"}
    out = m.mask_labels(labels)
    alias = out["instance"]
    assert alias.startswith("host-") and alias != "core-01"
    assert out["ifAlias"] == f"uplink-to-{alias} via 10.1.x.x"
    assert out["target"] == "10.20.x.x:161"
    assert out["user"] != "alice" and out["role"] == "core"
    assert m.resolve(f'up{{instance="{alias}"}}') == 'up{instance="core-01"}'
    assert m.unmask({"summary": f"{alias} 的上行口 down"}) == {"summary": "core-01 的上行口 down"}


def test_label_masker_is_a_noop_when_airgapped():
    m = LabelMasker("airgapped")
    labels = {"instance": "10.0.0.1:161"}
    assert m.mask_labels(labels) == labels


def test_dictionary_ignores_the_signed_pack_dir(monkeypatch, tmp_path):
    """The shipped compose sets RST_CONTENT_DIR=/app/state/content for content_store's
    signed packs. The network dictionary must still load from the bundled pack."""
    monkeypatch.setenv("RST_CONTENT_DIR", str(tmp_path))
    monkeypatch.delenv("RST_NETWORK_CONTENT_DIR", raising=False)
    assert metric_dict.content_dir() == metric_dict._DEFAULT_DIR
    assert metric_dict.entries()
    monkeypatch.setenv("RST_NETWORK_CONTENT_DIR", str(tmp_path))
    assert metric_dict.content_dir() == tmp_path
