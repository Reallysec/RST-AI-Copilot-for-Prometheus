# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""NL→PromQL eval judge (app/eval/nl2promql.py): pure helpers, no Prometheus."""
import asyncio

from eval import nl2promql as ev


def _rs(*rows):
    return {frozenset(labels.items()): v for labels, v in rows}


def test_compare_exact_and_projected():
    e = _rs(({"instance": "a"}, 1.0), ({"instance": "b"}, 2.0))
    assert ev.compare(e, dict(e)) == (True, "exact")
    g = _rs(({"instance": "a", "site": "x"}, 1.0), ({"instance": "b", "site": "x"}, 2.0))
    assert ev.compare(e, g) == (True, "labels-projected")


def test_compare_scale_only_when_allowed():
    e = _rs(({"instance": "a"}, 0.5), ({"instance": "b"}, 0.25))
    g = _rs(({"instance": "a"}, 50.0), ({"instance": "b"}, 25.0))
    assert ev.compare(e, g)[0] is False
    assert ev.compare(e, g, allow_scale=True) == (True, "scaled x100")
    bits = _rs(({"instance": "a"}, 4.0), ({"instance": "b"}, 2.0))  # x8 is a real error
    assert ev.compare(e, bits, allow_scale=True)[0] is False


def test_compare_tolerance():
    e = _rs(({"i": "a"}, 100.0),)
    g = _rs(({"i": "a"}, 103.0),)
    assert not ev.compare(e, g)[0]
    assert ev.compare(e, g, tol=0.05)[0]


def test_unit_words_block_scale():
    assert ev.UNIT_WORDS.search("campus-a 的平均 RTT（毫秒）")
    assert ev.UNIT_WORDS.search("利用率百分比")
    assert not ev.UNIT_WORDS.search("core-01 的 ping 时延")


def test_split_comparison():
    assert ev.split_comparison("rate(x[5m]) * 8 / (s * 1e6 > 0) > 0.8") == (
        "rate(x[5m]) * 8 / (s * 1e6 > 0)", ">", 0.8)
    assert ev.split_comparison('foo{a="x>1"} == 2') == ('foo{a="x>1"}', "==", 2.0)
    assert ev.split_comparison("x > 1 < 5") == ("x > 1", "<", 5.0)
    assert ev.split_comparison("a == 2 and on(i) b == 1") is None   # top-level and
    assert ev.split_comparison("a > bool 1") is None
    assert ev.split_comparison("a > b") is None
    assert ev.split_comparison("count(a == 0)") is None


def test_drop_redundant_matchers(monkeypatch):
    # fgX only exists on fortinet: vendor matcher is redundant, instance is not.
    counts = {'fgX{instance="fw-05",vendor="fortinet"}': 1, 'fgX{vendor="fortinet"}': 2,
              'fgX{instance="fw-05"}': 1, "fgX": 2}

    async def fake_count(sel, at):
        return counts.get(sel, 0)

    monkeypatch.setattr(ev, "_count", fake_count)
    out = asyncio.run(ev.drop_redundant_matchers('fgX{vendor="fortinet", instance="fw-05"} == 0', 0))
    assert out == 'fgX{instance="fw-05"} == 0'
    assert asyncio.run(ev.drop_redundant_matchers("sum by (instance) (fgX)", 0)) == "sum by (instance) (fgX)"


def test_result_set_keeps_name_only_for_mixed_metrics():
    mixed = {"resultType": "vector", "result": [
        {"metric": {"__name__": "a", "instance": "x"}, "value": [0, "1"]},
        {"metric": {"__name__": "b", "instance": "x"}, "value": [0, "2"]}]}
    assert len(ev.result_set(mixed)) == 2
    single = {"resultType": "vector", "result": [{"metric": {"__name__": "a", "instance": "x"}, "value": [0, "1"]}]}
    assert ev.result_set(single) == {frozenset({("instance", "x")}): 1.0}


def test_strip_set_operand_parens():
    f = ev.strip_set_operand_parens
    assert f("(a == 3) and on(i, j) (b == 10)") == "a == 3 and on(i, j) b == 10"
    assert f("(x > 1)") == "x > 1"
    assert f("(a or b) and c") == "(a or b) and c"          # precedence matters
    assert f("(a + b) * c") == "(a + b) * c"
    assert f("sum by (i) (a > 1) and b") == "sum by (i) (a > 1) and b"   # aggregation body
    assert f("rate(x[5m]) > 0 and (y / z > 0.7)") == "rate(x[5m]) > 0 and y / z > 0.7"


def test_split_is_stable():
    assert ev.split_of("bw-001") == ev.split_of("bw-001")
    assert {ev.split_of(f"x-{i}") for i in range(50)} == {"tune", "holdout"}
