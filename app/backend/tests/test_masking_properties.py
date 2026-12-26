# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Properties of masking over realistic label values, not over chosen examples:
nothing known leaks, everything comes back exactly, and the query still runs."""
import asyncio
import ipaddress
import itertools
import json
import re
import time

import pytest

from backend import alert_rules, llm, prom_client, rag
from backend.field_masking import LabelMasker, _net_regex, mask_text
from backend.validator import normalize_promql
from backend.tests.test_question_masking import out  # noqa: F401 — fixture

NAMES = ["BEIJING", "SW_CORE", "shanghai", "core-01", "CORE-SW-01", "agg-05.corp.example", "SWBJ03", "bj_dc1_fw2",
         "RT.HQ.1", "北京核心", "SW-上海-2", "核心交换机01", "Edge Router 7", "x1", "node(3)"]
IPS = ["10.20.30.40", "192.168.100.254", "172.16.0.1", "010.020.030.041", "2001:db8::a1", "fe80::1"]
# {n} is a device name, {i} an address: how descriptions, banners and alert texts are written.
VALUES = [
    # Cisco
    "TO_{n}_Gi0/1", "*** UPLINK TO {n} ***", "Link to {n}:GigabitEthernet1/0/24", "{n}-Te1/1/1", "##{n}##",
    "[{n}] Po10 / {i}", "conn-to-{n}-Hu1/0/1.100", "*** {n} {i} ***", "to {n}(Gi0/1)", "desc:{n}",
    # Huawei
    "TO_{n}_GE0/0/1", "uT:{n}:10GE1/0/1", "dT:{n}:(Eth-Trunk1)100GE1/0/1", "{n}_XGE0/0/1_{i}", "to-{n}-Eth-Trunk10",
    "至{n}上联口", "上联{n}_{i}", "HUAWEI, Quidway Series, {n}, GE0/0/1 Interface",
    # H3C
    "{n}_Ten-GigabitEthernet1/0/49", "TO-{n}-BAGG1", "{n}:Vlan-interface100", "GW_{i}_{n}", "互联{n}（{i}）",
    # Juniper
    "{n}:xe-0/0/1.0", "core|{n}|ae0", "BB: {n} et-0/0/0 [10G]", "{n}/ge-1/0/3", "peer={n} ip={i}/30",
    # other places a name or an address turns up
    "{i}", "{i}:9116", "http://{i}:9090/{n}", "ip{i}", "TO_{i}", "{i}-{n}", "{i}~{n}", "{i}, {n}.", "{n}\\{n}",
    'user "{n}" from {i}', "{n}@corp.example", "IF{i}_1", "1.{i} 宕机", "{i}: down", "peer {i}.", "TEL_13800138000_{n}", "50% {n} $1 .* [a-z]+",
]
TABLE = [(n, i, v.replace("{n}", n).replace("{i}", i))
         for (k, v), n in itertools.product(enumerate(VALUES), NAMES) for i in [IPS[(k + len(n)) % len(IPS)]]]


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # PromQL strings use the same escapes for these


def _re2(value: str) -> str:
    return re.sub(r"([\\.+*?()|\[\]{}^$])", r"\\\1", value)  # Go's regexp.QuoteMeta


def _strip(sent: str) -> str:
    return re.sub(r"(?:host-[0-9a-f]{6}|masked\w+?-\d+)(?:~\d+)?", "@", sent)


def _assert_hidden(sent: str, name: str, ip: str, value: str) -> None:
    for text in (_strip(sent), re.sub(r"\\+(.)", r"\1", _strip(sent))):  # also behind regex escapes
        assert not re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text), (value, sent)
        assert not ("{i}" in value or ip in value) or ip not in text, (value, sent)


@pytest.mark.parametrize("reversible", [True, False])
@pytest.mark.parametrize("mode", ["cloud", "private"])
@pytest.mark.parametrize("metrics", [(), ("up", "ifHCInOctets")])
def test_label_values_hide_names_and_addresses(mode, reversible, metrics):
    for name, ip, value in TABLE:
        m = LabelMasker(mode, inventory=NAMES, reversible=reversible, metrics=metrics)
        for key in ("ifAlias", "ifDescr", "summary"):
            sent = m.mask_labels({key: value})[key]
            _assert_hidden(sent, name, ip, value)
            if reversible:
                assert m.unmask({key: sent}) == {key: value}


def test_a_name_known_only_from_the_same_series_is_hidden():
    for name, ip, value in TABLE:
        m = LabelMasker("cloud")
        sent = json.dumps(m.mask_labels({"instance": f"{name}:9116", "ifAlias": value}), ensure_ascii=False)
        _assert_hidden(sent, name, "never", value)


def test_expressions_built_from_label_values_round_trip_and_run():
    for name, ip, value in TABLE:
        for op, text in (("=", value), ("=~", _re2(value)), ("=~", f".*{_re2(value)}.*")):
            expr = f"rate(ifHCInOctets{{ifAlias{op}{_quote(text)}}}[5m]) * 8 > 15000000000"
            m = LabelMasker("cloud", inventory=NAMES, reversible=True)
            m.learn_expr(expr)
            sent = m.mask_expr(expr)
            _assert_hidden(sent, name, ip, value)
            assert m.unmask({"expr": sent}) == {"expr": expr}
            assert m.leftover(expr) is None
            assert normalize_promql({"expr": expr})["expr"] == expr


def test_the_same_values_in_a_question():
    for name, ip, value in TABLE:
        m = LabelMasker("cloud", inventory=NAMES, reversible=True, metrics=["up"])
        for q in (f'哪些接口的描述是 ifAlias="{value}"？', f"查一下 {value} 的流量"):
            m.learn_text(q)
            sent = m.mask_text(q)
            _assert_hidden(sent, name, ip, value)
            assert m.unmask(sent) == q


# ── metric names in free text ───────────────────────────────────────────────

def test_only_a_real_metric_name_keeps_a_device_word_readable():
    known = ["prometheus_tsdb_head_series", "prometheus:cpu:rate5m", "beijing_total"]
    m = LabelMasker("cloud", inventory=["prometheus", "beijing"], reversible=True, metrics=known)
    for name in known:
        assert m.mask_text(f"{name} 的趋势") == f"{name} 的趋势"
    assert "beijing" not in m.mask_text("to_beijing_ge0 beijing:ge0/0/1 beijing_total2")
    # In a label value or a quoted string it is never a metric.
    assert "beijing" not in m.mask_labels({"ifAlias": "beijing_total"})["ifAlias"]
    assert "beijing" not in m.mask_text('x{ifAlias=~"beijing_total.*"}')
    assert m.mask_labels({"__name__": "beijing_total"}) == {"__name__": "beijing_total"}


# ── networks ────────────────────────────────────────────────────────────────

def _matcher(expr: str):
    op, raw = re.search(r'instance\s*([=!]~)\s*"((?:[^"\\]|\\.)*)"', expr).groups()
    rx = re.compile(json.loads(f'"{raw}"'))
    return op, lambda v: rx.fullmatch(v) is not None


@pytest.mark.parametrize("prefix", range(8, 33))
def test_a_network_regex_matches_its_addresses_only(prefix):
    for base in ("10.200.199.72", "172.31.255.255", "10.1.2.0", "192.0.100.9"):
        net = ipaddress.ip_network(f"{base}/{prefix}", strict=False)
        rx = re.compile(_net_regex(net))
        a, b, c, d = net.network_address.packed
        near = [f"{a}.{b}.{c}.{n}" for n in range(256)] + [f"{a}.{b}.{n}.{d}" for n in range(256)] \
            + [f"{a}.{n}.{c}.{d}" for n in range(256)] + [f"{n}.{b}.{c}.{d}" for n in range(256)]
        for ip in near:
            assert (rx.fullmatch(ip) is not None) == (ipaddress.ip_address(ip) in net), (net, ip)


@pytest.mark.parametrize("prefix", range(17, 32))
@pytest.mark.parametrize("wrote", [
    "{n}", "{n}.*", "{n}:.*", "{n}.+", "{n}:.+", "{n}:\\\\d+", "{n}:[0-9]+", "{n}(:.*)?", "{n}(?::.*)?", "{n}(:\\\\d+)?",
    "{n}:?.*", "^{n}.*$", "({n}).*", "({n}|core-01).*", "({n}|core-01):.*", "core-01|{n}", "(?:{n}):.*", ".*{n}.*",
])
def test_a_placeholder_network_matches_exactly_however_it_is_written(prefix, wrote):
    net = ipaddress.ip_network(f"10.20.133.77/{prefix}", strict=False)
    m = LabelMasker("cloud", reversible=True)
    alias = re.search(r"maskednet-\d+", m.mask_text(f"{net} 的设备")).group(0)
    _, match = _matcher(m.unmask({"expr": f'up{{instance=~"{wrote.replace("{n}", alias)}"}}'})["expr"])
    a, b, c, d = net.network_address.packed
    for ip in [f"{a}.{b}.{c}.{n}" for n in range(256)] + [f"{a}.{b}.{n}.{d}" for n in range(256)] + ["110.20.133.77"]:
        inside = ipaddress.ip_address(ip) in net
        for port in ("", ":161", ":9116"):
            assert match(ip + port) == inside, (net, wrote, ip + port)


def test_a_network_in_an_exact_matcher_becomes_a_regex():
    m = LabelMasker("cloud", reversible=True)
    m.mask_text("10.1.2.8/30")
    for wrote, op in (('up{instance="maskednet-1"}', "=~"), ('up{instance!="maskednet-1"}', "!~")):
        got, match = _matcher(m.unmask({"expr": wrote})["expr"])
        assert got == op and match("10.1.2.9:161") and not match("10.1.2.80:161")


@pytest.mark.parametrize("payload", [
    '{"query": "up{instance=~\\"maskednet-1.*\\"}"}', '{"query": {"promql": "up{instance=~\\"maskednet-1.*\\"}"}}',
    '{"query": {"expr": "up{instance=~\\"maskednet-1.*\\"}"}}',
])
@pytest.mark.parametrize("repaired", [False, True])
def test_every_answer_form_gets_its_network(out, payload, repaired):  # noqa: F811
    out(llm, *(['{"query": "bad"}'] if repaired else []), payload)
    expr = asyncio.run(llm.generate_promql("10.1.2.8/30 在线吗"))["query"]["expr"]
    _, match = _matcher(expr)
    assert match("10.1.2.9:161") and not match("10.1.2.80:161")


@pytest.mark.parametrize("q", ["10.1.2.8/30", "10.1.2.128/25", "10.1.200.0/22"])
def test_the_follow_up_hides_the_network_again(q):
    m = LabelMasker("cloud", reversible=True)
    net = m.mask_text(q)
    expr = m.unmask({"expr": f'up{{instance=~"{net}.*"}}'})["expr"]
    m = LabelMasker("cloud", reversible=True)
    sent = m.mask_expr(expr)
    assert not re.search(r"10\D+1\D+(2|\()", sent) and m.unmask({"expr": sent}) == {"expr": expr}
    assert len(expr) < 200


# ── the guard ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value", ["*** UPLINK TO ISP ***", "***", "a***b", "net 10.1.2.x", "VLAN 10.1.x.x", "x***@corp"])
def test_the_users_own_text_is_never_refused(monkeypatch, value):
    async def ok(*a, **kw):
        return {"ok": True, "error": None, "unverified": True}

    monkeypatch.setattr(prom_client, "validate", ok)
    expr = f'ifOperStatus{{ifAlias="{value}"}}'
    assert normalize_promql({"expr": expr})["expr"] == expr
    rule = {"alert": "A", "expr": expr, "labels": {"severity": "warning"}, "annotations": {"summary": "s"}}
    assert asyncio.run(alert_rules.validate(rule))["ok"]
    # The model repeats what it was shown: from the question, or from a real label value.
    m = LabelMasker("cloud", reversible=True)
    m.mask_text(f"描述为 {value} 的口")
    assert asyncio.run(llm.validate_query({"expr": expr}, m))["ok"]
    m = LabelMasker("cloud")
    m.mask_labels({"ifAlias": value})
    assert m.leftover(expr) is None


def test_what_masking_made_of_a_value_is_refused():
    m = LabelMasker("cloud")
    shown = m.mask_labels({"user": "zhangsan", "instance": "10.20.30.40:161", "owner": "li", "note": "a@corp.example"})
    for key, value in shown.items():
        assert m.leftover(f'x{{{key}="{value}"}}'), (key, value)


# ── credentials ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("secret", [
    "Basic dXNlcjpwYXNzd29yZA==", "Basic dXNlcjpwYXNzd29yZA", "Basic dXNlcjpwYXNzMQ", "basic YWRtaW46YWRtaW4=",
    "Bearer abcdefghijklmnopqrstuvwx", "Bearer abcdefgh12345678", "bearer A.b-c_d~e/f+g0123456789",
])
@pytest.mark.parametrize("text", ["{}", "{}.", "用 {}，再试", "({})", "curl -H 'X-Auth: {}'", "{};"])
def test_credentials_are_hidden_with_any_punctuation(secret, text):
    text, token = text.format(secret), secret.split()[1].rstrip("=")
    assert token not in mask_text(text, "cloud") and token not in mask_text(text, "private")
    m = LabelMasker("cloud", reversible=True)
    assert token not in m.mask_text(text) and m.unmask(m.mask_text(text)) == text


@pytest.mark.parametrize("text", [
    "basic information", "Basic ifHCInOctets query", "basic configuration.", "bearer configuration", "basic-info",
    "Basic monitoring", "basic interface statistics", "basic throughput", "Basic availability",
])
def test_ordinary_words_after_basic_and_bearer_stay(text):
    assert mask_text(text, "cloud") == text == LabelMasker("cloud", reversible=True).mask_text(text)


@pytest.mark.parametrize("oid", ["1.3.6.1.10.20.30.40", ".1.3.6.1.2.1.1.5.0", "1.0.8802.1.1.2.1.4.1.1.9"])
def test_an_oid_stays_readable_in_a_question(oid):
    assert oid in LabelMasker("cloud", reversible=True).mask_text(f"OID {oid} 是什么")


@pytest.mark.parametrize("text", ["7.10.20.30.40", "10.20.30.40.7", "10.20.30.40.999", "5.4.10.20.30.40", "10.20.30.40.5.999"])
def test_an_address_with_an_index_around_it_is_hidden(text):
    for wrap in ("{}", "行 {} 宕机", "x_{}_y"):
        m = LabelMasker("cloud", reversible=True)
        sent = m.mask_text(wrap.format(text))
        assert "20.30" not in sent and m.unmask(sent) == wrap.format(text)


# ── an address behind digits, a name or a placeholder ───────────────────────

def _everywhere(m, text):
    """`text` as a question, knowledge-base text, a label value and in an expression;
    each comes back exactly (knowledge text is only sent)."""
    expr = f'x{{ifAlias="{text}"}} > 1'
    sent = {"question": m.mask_text(text), "label": m.mask_labels({"ifAlias": text})["ifAlias"], "expr": m.mask_expr(expr)}
    assert m.unmask(sent) == {"question": text, "label": text, "expr": expr}
    return [*sent.values(), rag._augment("Q", [{"title": text, "content": f"STRING: {text} = 0:1a"}], m)]


@pytest.mark.parametrize("digits", range(1, 11))
def test_an_address_after_any_number_is_hidden(digits):
    prefixes = {str(d) * digits for d in range(10)} | {str(10 ** digits - 1 - d) for d in range(10)} \
        | {("1002" * 3)[:digits], ("2026" * 3)[:digits], ("12" * 5)[:digits]}
    for p in prefixes:
        for text in (f"{p}.10.20.30.40", f"ipNetToMediaPhysAddress.{p}.10.20.30.40", f"{p}.10.20.30.40.{p}",
                     f"10.20.30.40.161.10.20.30.40.{p}"):
            for sent in _everywhere(LabelMasker("cloud", reversible=True), text):
                assert "20.30" not in sent, (text, sent)
            assert "20.30.40" not in LabelMasker("cloud").mask_text(text)


def test_an_address_after_any_placeholder_is_hidden():
    for n in range(1, 1000):
        name = f"sw-{n:03d}"
        m = LabelMasker("cloud", inventory=[name], reversible=True)
        for sent in _everywhere(m, f"{name}.10.20.30.40"):
            assert "20.30" not in sent and name not in sent, sent
    m = LabelMasker("cloud", reversible=True)
    for n in range(1, 1000):
        alias = m.mask_text(f"172.16.{n // 250}.{n % 250}")
        assert alias == f"maskedip-{n}"
        for where in ("text", "value", "code"):
            sent = m._replace_ips(f"{alias}.172.16.0.1", where)
            assert sent == f"{alias}.maskedip-1" and m.unmask(sent).endswith(".172.16.0.1")


@pytest.mark.parametrize("oid,hidden", [
    ("1.3.6.1.2.1.4.22.1.2.10001.10.20.30.40", True), ("1.3.6.1.2.1.15.3.1.2.10.20.30.40", True),
    ("1.0.8802.1.1.2.1.4.2.1.3.0.12.1.1.4.10.20.30.40", True),
    ("1.3.6.1.4.1.25506.2.6.1.1.1.1.6", False), ("1.3.6.1.2.1.31.1.1.1.6.10001", False), ("2.16.840.1.113883.3.4.5", False),
    ("1.3.6.1.2.1.4.31.1.1.4.1", False), ("0.9.2342.19200300.100.1.1", False),
])
def test_an_oid_is_readable_except_for_an_address_index(oid, hidden):
    for sent in _everywhere(LabelMasker("cloud", reversible=True), oid):
        assert ("20.30" not in sent and oid[:20] in sent) if hidden else oid in sent


# ── networks as label values ────────────────────────────────────────────────

@pytest.mark.parametrize("spelled", ["10.1.2.0/24", "10.1.2.8/30", "10.1.2.x"])
def test_a_network_that_is_itself_a_label_value_still_matches(spelled):
    m = LabelMasker("cloud", reversible=True)
    assert m.mask_text(f"DHCP 网段 {spelled} 的使用率").startswith("DHCP 网段 maskednet-1")
    for wrote in ('="maskednet-1"', '!="maskednet-1"', '=~"maskednet-1"', '=~"maskednet-1.*"', '=~"(maskednet-1|a)"'):
        got = m.unmask({"expr": f"dhcp_used{{instance{wrote}}}"})["expr"]
        _, match = _matcher(got)
        assert match(spelled) and match("10.1.2.9:161") and not match("10.1.3.0/24") and not match("10.1.20.9"), got


def test_an_address_prefix_does_not_match_a_longer_address():
    m = LabelMasker("cloud", reversible=True)
    m.mask_text("10.1.2.3 的 CPU")
    for tail in (".*", ".+"):
        _, match = _matcher(m.unmask({"expr": f'u{{instance=~"maskedip-1{tail}"}}'})["expr"])
        assert match("10.1.2.3:9116") and not match("10.1.2.30:9116")
    # What the user wrote stays what the user wrote.
    expr = 'u{instance=~"10.1.2.3.*"}'
    assert m.unmask({"expr": m.mask_expr(expr)}) == {"expr": expr}


@pytest.mark.parametrize("unit", ["a", "a_", "a1", "a中", "1.", "\\"])
def test_long_text_without_separators_is_no_problem(unit):
    text = unit * (40_000 // len(unit))
    t = time.perf_counter()
    m = LabelMasker("cloud", inventory=["core-01"], reversible=True)
    assert m.unmask(m.mask_text(text)) == text
    assert time.perf_counter() - t < 5  # quadratic: most of a minute
