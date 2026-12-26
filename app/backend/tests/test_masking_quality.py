# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Masking must not cost answers: what is not a secret stays as typed, everything else
comes back exactly, no masking marker is ever run as PromQL, and it stays fast."""
import asyncio
import json
import re
import threading
import time
from pathlib import Path

import pytest
import yaml

from backend import alert_rules, llm, prom_client, rag
from backend.field_masking import AliasStream, LabelMasker
from backend.network import context
from backend.validator import normalize_promql

from backend.tests.test_question_masking import out  # noqa: F401 — fixture

ROOT = Path(__file__).resolve().parents[1]
EVAL = yaml.safe_load((ROOT / "content/network/eval/nl2promql.yaml").read_text(encoding="utf-8"))["items"]
DEVICE = re.compile(r"\b(?:wan|core|fw|agg|acc|oob)-\d+\b", re.I)
LAB_DEVICES = ["wan-01", "core-01", "core-02", "oob-01", *(f"fw-{i:02d}" for i in range(1, 11)),
               *(f"agg-{i:02d}" for i in range(1, 7)), *(f"acc-{i:02d}" for i in range(1, 11))]
VENDORS = ["huawei", "h3c", "cisco"]


def _masker(inventory=(), not_hosts=(), mode="cloud"):
    return LabelMasker(mode, inventory=inventory, not_hosts=not_hosts, reversible=True)


def _expr(m, expr):
    m.learn_expr(expr)
    masked = m.mask_expr(expr)
    assert m.unmask({"expr": masked}) == {"expr": expr}
    return masked


# ── the evaluation set ──────────────────────────────────────────────────────

@pytest.mark.parametrize("inventory", [LAB_DEVICES, []], ids=["inventory", "no inventory"])
def test_evaluation_questions_change_only_where_they_name_a_device(inventory):
    changed = []
    for item in EVAL:
        q = item["question"]
        m = _masker(inventory)
        m.learn_text(q)
        masked = m.mask_text(q)
        assert m.unmask(masked) == q, item["id"]
        assert not DEVICE.search(masked), item["id"]
        # Everything around the device names is untouched.
        if re.sub(r"host-[0-9a-f]{6}", "@", masked) != DEVICE.sub("@", q):
            changed.append((item["id"], q, masked))
    assert not changed


@pytest.mark.parametrize("inventory", [LAB_DEVICES, []], ids=["inventory", "no inventory"])
def test_every_expected_promql_survives_the_round_trip(inventory):
    n = 0
    for item in EVAL:
        for expr in item["promql"]:
            masked = _expr(_masker(inventory), expr)
            assert not DEVICE.search(masked), item["id"]
            # Outside the quoted strings nothing changes at all.
            bare = re.compile(r'"(?:[^"\\]|\\.)*"')
            assert bare.sub("", masked) == bare.sub("", expr), item["id"]
            n += 1
    assert n > 200


# ── numbers and words that only look like secrets ───────────────────────────

@pytest.mark.parametrize("expr", [
    "rate(ifHCInOctets[5m])*8 > 15000000000", "hrStorageSize > 17179869184", "15000000000 < x",
    "count_values('v', x) == 13800138000", "x[5m:1m] offset 1d", "ifMtu-9000", "prometheus_tsdb_head_series",
])
def test_nothing_outside_quotes_is_touched(expr):
    assert _expr(_masker(["prometheus", "MTU"]), expr) == expr


@pytest.mark.parametrize("text", [
    "哪些端口入流量超过 15000000000 bps", "内存大于17179869184的设备", "ports above 15000000000",
    "rate(ifHCInOctets[5m])*8 > 15000000000", "17179869184 bytes of memory",
    "show the basic information of the router", "basic configuration", "bearer configuration of the MPLS",
])
def test_readable_text_stays_readable(text):
    for m in (_masker(), LabelMasker("cloud"), LabelMasker("private")):
        m.learn_text(text)
        assert m.mask_text(text) == text


@pytest.mark.parametrize("secret", [
    "13800138000", "alice@corp.example", "Bearer 9f8e7d6c5b4a39281706", "Basic YWxpY2U6aHVudGVyMg==",
    "Authorization: Basic abcdefgh", "ghp_abcdefghijklmnopqrstuvwxyz", "AKIA0123456789ABCDEF",
])
def test_a_secret_is_masked_and_comes_back_in_a_question(secret):
    text = f"联系人 {secret} 说的端口"
    m = _masker()
    masked = m.mask_text(text)
    assert secret not in masked and "REDACTED" not in masked and m.unmask(masked) == text
    assert secret not in LabelMasker("cloud").mask_text(text)
    assert secret not in _expr(_masker(), f'x{{ifAlias="{secret}"}} > 15000000000')


# ── no marker is run ────────────────────────────────────────────────────────

MARKED = ["rate(x[5m]) > [PHONE_REDACTED]", 'x{token="[REDACTED]"}', 'up{instance="maskedip-9"}']
SHAPED = ['up{instance="10.1.x.x"}', r'up{instance=~"10\\.1\\.x\\.x.*"}', 'up{instance="10.1.2.x"}',
          'x{owner="***@corp.example"}', 'up{instance="2001:0db8::x"}']


@pytest.mark.parametrize("expr", MARKED + SHAPED)
def test_a_marker_the_model_wrote_never_reaches_prometheus(monkeypatch, expr):
    async def no(*a, **kw):
        raise AssertionError("sent to Prometheus")

    for fn in ("validate", "query", "query_range"):
        monkeypatch.setattr(prom_client, fn, no)
    assert not asyncio.run(llm.validate_query({"expr": expr}, _masker()))["ok"]
    if expr in MARKED:  # nobody types these: refused wherever a query can run
        with pytest.raises(ValueError):
            normalize_promql({"expr": expr})
        rule = {"alert": "A", "expr": expr, "labels": {"severity": "warning"}, "annotations": {"summary": "s"}}
        assert not asyncio.run(alert_rules.validate(rule))["ok"]


def test_a_marker_is_repaired(out):  # noqa: F811
    r = out(llm, '{"query":{"expr":"up{instance=\\"10.20.x.x\\"}"},"confidence":"high"}', '{"query":{"expr":"up"}}')
    g = asyncio.run(llm.generate_promql("哪些设备在线"))
    assert g["query"]["expr"] == "up" and g["repaired"] == 1 and len(r.sent) == 2


def test_a_threshold_in_an_earlier_query_is_kept(out):  # noqa: F811
    big = "rate(ifHCInOctets[5m])*8 > 15000000000"
    r = out(llm, json.dumps({"query": {"expr": big}}))
    g = asyncio.run(llm.generate_promql("只看核心", [{"question": "流量超过 15G 的口", "promql": {"expr": big}}]))
    assert big in r.sent[0] and g["query"]["expr"] == big and r.validated[-1] == big


# ── words that are also device names ────────────────────────────────────────

def test_vendor_names_are_never_device_names(out, monkeypatch):  # noqa: F811
    async def label_values(name, *a, **kw):
        return {"lldpRemSysName": ["H3C", "HUAWEI"], "instance": ["prometheus:9090", "core-77"],
                "vendor": VENDORS, "job": ["prometheus", "core-77"], "__name__": ["up"]}.get(name, [])

    monkeypatch.setattr(prom_client, "label_values", label_values)
    context.reset_live_values()
    r = out(llm, '{"query":{"expr":"up{vendor=\\"h3c\\"}"}}')
    monkeypatch.setattr(prom_client, "label_values", label_values)
    g = asyncio.run(llm.generate_promql("H3C 设备 CPU，还有 core-77 和 prometheus_tsdb_head_series"))
    assert g["query"]["expr"] == 'up{vendor="h3c"}'
    assert "H3C 设备 CPU" in r.sent[0] and "huawei" in r.sent[0] and "prometheus_tsdb_head_series" in r.sent[0]
    assert "core-77" not in r.sent[0]


def test_a_vendor_word_is_no_device_even_without_a_vendor_label():
    m = _masker(["HUAWEI"])
    m.learn({"sysName": "HUAWEI"})
    assert m.mask_text("huawei / HUAWEI") == "huawei / HUAWEI"
    assert m.mask_labels({"sysName": "HUAWEI"}) == {"sysName": "HUAWEI"}


def test_metric_identifiers_are_kept_but_underscored_descriptions_are_masked():
    m = _masker(["prometheus", "SWBJ03"])
    text = "prometheus_tsdb_head_series up_to_SWBJ03"
    masked = m.mask_text(text)
    assert masked.startswith("prometheus_tsdb_head_series up_to_host-")
    assert m.unmask(masked) == text


# ── regex spellings ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("expr,leaks", [
    (r'up{instance=~"10\\.20\\.30\\.40:.*"}', "20"), (r'up{instance=~"10[.]20[.]30[.]40.*"}', "20"),
    (r"up{instance=~`10\.20\.30\.40:9116`}", "20"),
    (r'up{instance=~"10\\.20\\.30\\..*"}', "30"), ('up{instance=~"10.20.30.*"}', "30"),
    (r'up{instance=~"fw2\\.corp\\.example|sw1\\.corp\\.example:.*"}', "corp"),
    (r'up{instance=~"agg-05\\.corp\\.example:.*"}', "corp"), ('up{instance=~"agg-05[.]corp[.]example"}', "corp"),
    ('up{instance="AGG-05"}', "AGG"),
])
@pytest.mark.parametrize("inventory", [[], ["agg-05"], ["agg-05.corp.example"]], ids=["none", "short", "full"])
def test_escaped_names_are_masked_and_keep_their_spelling(expr, leaks, inventory):
    assert leaks not in _expr(_masker(inventory), expr)


def test_one_device_keeps_one_name_in_both_spellings():
    m = _masker(["agg-05.corp.example"])
    a = m.mask_text("agg-05.corp.example")
    masked = m.mask_expr(r'up{instance=~"agg-05\\.corp\\.example:.*"}')
    assert a in masked and m.unmask(a) == "agg-05.corp.example"
    s = AliasStream(m)
    assert "".join([s.feed(c) for c in masked] + [s.flush()]) == r'up{instance=~"agg-05\\.corp\\.example:.*"}'


def test_the_domain_of_a_known_short_name_is_masked():
    m = _masker(["agg-05"])
    m.learn_text("agg-05.corp.example CPU")
    assert "corp" not in m.mask_text("agg-05.corp.example CPU")


# ── networks ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,hits,misses", [
    ("10.1.2.0/24", ["10.1.2.7", "10.1.2.7:9116"], ["10.1.20.7", "10.1.3.7", "110.1.2.7"]),
    ("10.1.2.x", ["10.1.2.7:9116"], ["10.1.3.7"]),
    ("10.1.2 网段", ["10.1.2.7"], ["10.1.3.7"]),
    ("10.1.4.0/23", ["10.1.4.1", "10.1.5.1"], ["10.1.6.1", "10.1.45.1"]),
    ("10.1.2.64/26", ["10.1.2.64", "10.1.2.127:161"], ["10.1.2.63", "10.1.2.128"]),
])
def test_a_network_can_be_queried_without_showing_it(text, hits, misses):
    m = _masker()
    q = f"{text} 里的设备 CPU"
    masked = m.mask_text(q)
    assert "10.1.2" not in masked and "10.1.4" not in masked and m.unmask(masked) == q
    net = re.search(r"maskednet-\d+", masked).group(0)
    assert net in m.note()
    expr = m.unmask({"expr": f'cpu{{instance=~"{net}.*"}}'})["expr"]
    rx = re.compile(json.loads(re.search(r'".*"', expr).group(0)))
    assert all(rx.fullmatch(h) for h in hits) and not any(rx.fullmatch(h) for h in misses)
    # The follow-up sends that query back to the model.
    follow = _expr(_masker(), expr)
    assert not re.search(r"10\D+1\D+[24]\b", follow)


@pytest.mark.parametrize("mode,text", [("cloud", "10.1.0.0/16"), ("cloud", "10.1.x.x"), ("private", "10.1.2.0/24"),
                                       ("private", "10.1.2.x")])
def test_a_network_the_level_may_show_stays_readable(mode, text):
    assert _masker(mode=mode).mask_text(f"{text} 的设备") == f"{text} 的设备"


# ── cost ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("known", [False, True])
def test_a_long_device_list_is_masked_in_linear_time(known):
    names = [f"sw-bj-{i:05d}" for i in range(4000)]
    chunks = rag._chunk_text("\n".join(f"{n},10.{i // 250}.{i % 250}.1,S5720" for i, n in enumerate(names)))
    t = time.perf_counter()
    m = LabelMasker("cloud", inventory=names if known else ())
    m.learn_text(*chunks)
    masked = "\n".join(m.mask_text(c) for c in chunks)
    assert time.perf_counter() - t < 15  # was 134 s; takes well under a second
    assert "sw-bj-" not in masked
    assert len(set(re.findall(r"host-[0-9a-f]{6}", masked))) == len(names)  # no two share a name


def test_embedding_masks_off_the_event_loop(out, monkeypatch):  # noqa: F811
    out(llm)
    seen = []
    real = LabelMasker.mask_text
    monkeypatch.setattr(LabelMasker, "mask_text", lambda self, s: (seen.append(threading.current_thread()), real(self, s))[1])
    asyncio.run(rag._embed(["core-01"]))
    assert seen and threading.main_thread() not in seen


# ── live names ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["error", "hang"])
def test_one_failing_label_does_not_drop_the_others(monkeypatch, caplog, how):
    async def label_values(name, *a, **kw):
        if name == "job":
            if how == "hang":
                await asyncio.sleep(30)
            raise prom_client.SourceError("x")
        return {"instance": ["SWBJ03:9116"]}.get(name, [])

    monkeypatch.setattr(prom_client, "label_values", label_values)
    m = asyncio.run(context.label_masker(reversible=True))
    assert "SWBJ03" not in m.mask_text("SWBJ03 CPU")
    assert any(r.levelname == "WARNING" and "live_names" in r.getMessage() for r in caplog.records)


def test_a_label_that_fails_later_keeps_its_last_names(monkeypatch):
    down = []

    async def label_values(name, *a, **kw):
        if down:
            raise prom_client.SourceError("x")
        return {"instance": ["SWBJ03:9116"]}.get(name, [])

    monkeypatch.setattr(prom_client, "label_values", label_values)
    monkeypatch.setattr(context, "_LIVE_TTL_S", 0)

    async def run():
        await context.label_masker()
        down.append(1)
        return await context.label_masker()

    assert "SWBJ03" not in asyncio.run(run()).mask_text("SWBJ03 CPU")


def test_concurrent_requests_share_one_bounded_refresh(monkeypatch):
    calls = []

    async def label_values(name, *a, **kw):
        calls.append((name, kw))
        await asyncio.sleep(0.01)
        return ["SWBJ03"] if name == "instance" else []

    monkeypatch.setattr(prom_client, "label_values", label_values)

    async def run():
        return await asyncio.gather(*(context.label_masker() for _ in range(20)))

    assert all("SWBJ03" not in m.mask_text("SWBJ03") for m in asyncio.run(run()))
    assert len(calls) == len({n for n, _ in calls}) == 9
    assert all(kw.get("limit") and kw.get("start") for _, kw in calls)


# ── corner cases ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "site BJ-DC1 device bj-dc1-sw01", "uplink-to-CORE-01 on core-01", "SW-9 and sw-9",
    "OID 1.3.6.1.2.1.1.5", "xe-0/0/1 ge-1/0/3 on fw-01", "10.1.2.3/24, http://10.1.2.3:9090/x, fe80::1 at 12:00:00",
])
def test_text_comes_back_as_typed(text):
    m = _masker(["core-01"])
    m.learn_text(text)
    masked = m.mask_text(text)
    assert m.unmask(masked) == text
    assert not re.search(r"(?i)core-01|sw01|sw-9|10\.1\.2|fe80", masked)
    assert "1.3.6.1.2.1.1.5" in masked or "OID" not in text


@pytest.mark.parametrize("expr", ['up{instance="core-01}', "topk(5, x) # core-01 note", "up{instance=core-01}"])
def test_a_broken_expression_leaks_nothing_known(expr):
    assert "core-01" not in _expr(_masker(["core-01"]), expr)
