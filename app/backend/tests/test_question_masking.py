# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Text a person types (question, rule request, correction, KB article) is masked before it
reaches the model or the embedding service, and the answer still names the real device.

Outgoing traffic is captured at the router and at the embedding client, i.e. exactly what
would leave the gateway."""
import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from backend import (
    corrections, detection_rule, explain, investigate, llm, metric_dict, prom_client, rag, suggest_angles,
)
from backend.field_masking import AliasStream, LabelMasker

INVENTORY = "agg-05.corp.example"
LIVE = "SWBJ03"               # only Prometheus knows it, and it has no hyphen
UNKNOWN = "edge-77"           # nobody knows it, but it looks like a device
IP = "10.20.30.40"
USER = "zhangsan"
SECRETS = ("agg-05", LIVE, UNKNOWN, IP, USER)


class Router:
    """Plays the model. `reply` sees everything sent so far and may stream in small pieces."""
    providers = [SimpleNamespace(enabled=True)]

    def __init__(self, *replies, piece=3):
        self.replies, self.sent, self.piece = list(replies), [], piece

    def _next(self, messages):
        self.sent.append(json.dumps(messages, ensure_ascii=False))
        r = self.replies.pop(0)
        return r(messages[-1]["content"] if len(self.sent) > 1 else self.sent[0]) if callable(r) else r

    async def chat_completion(self, *, messages, **kw):
        text = self._next(messages)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))]), None

    async def chat_completion_stream(self, *, messages, **kw):
        text = self._next(messages)
        provider = SimpleNamespace(id="p")

        def chunk(**delta):
            return provider, SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(**delta))], usage=None)

        for i in range(0, len(text), self.piece):
            yield chunk(reasoning_content=text[i:i + self.piece], content=None)
        for i in range(0, len(text), self.piece):
            yield chunk(content=text[i:i + self.piece])


@pytest.fixture
def out(monkeypatch):
    """Cloud masking, one device in the inventory, one only in Prometheus."""
    monkeypatch.setenv("RST_MASKING_MODE", "cloud")
    embedded: list[str] = []
    validated: list[str] = []

    async def label_values(name, *a, **kw):
        return {"instance": [f"{LIVE}:9116"], "model": ["S5700-28C"], "site": ["bj-dc1"],
                "__name__": ["ifHCInOctets", "up"]}.get(name, [])

    async def validate(expr, **kw):
        validated.append(expr)
        bad = "bad" in expr
        return {"ok": not bad, "unverified": False,
                "error": f'parse error near {{instance="{UNKNOWN}-b", user="{USER}"}} at {IP}' if bad else None}

    async def query(expr, *a, **kw):
        return {"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]}

    monkeypatch.setattr(prom_client, "label_values", label_values)
    monkeypatch.setattr(prom_client, "validate", validate)
    monkeypatch.setattr(prom_client, "query", query)
    monkeypatch.setattr("backend.network.context.db.enabled", lambda: True)
    monkeypatch.setattr("backend.network.context.store.device_names", lambda: [INVENTORY])

    class Embedder:
        async def embed_texts(self, texts):
            embedded.extend(texts)
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(rag, "embedding_configured", lambda: True)
    monkeypatch.setattr(rag, "get_embedding_client", lambda: Embedder())

    async def dims(self):
        return 2

    async def rows(sql, params=()):
        return [{"doc_id": "d", "chunk_id": "c", "title": f"{UNKNOWN} notes", "metadata": {"source": "upload"},
                 "content": f'{INVENTORY} and {LIVE} sit at {IP}, user="{USER}"', "score": 0.9}] if "score" in sql else []

    rag.reset()  # another test may have left its own index_dims on the shared instance
    monkeypatch.setattr(rag.KnowledgeBase, "index_dims", dims)
    monkeypatch.setattr(rag.db, "arows", rows)
    metric_dict.reset_cache()

    def use(mod, *replies, **kw):
        r = Router(*replies, **kw)
        monkeypatch.setattr(mod, "get_router", lambda: r)
        r.embedded, r.validated = embedded, validated
        return r

    yield use
    metric_dict.reset_cache()


def _clean(*texts):
    assert texts
    for text in texts:
        for s in SECRETS:
            assert s.lower() not in text.lower(), f"{s} in {text[-3000:]}"


def _token(sent: str, before: str) -> str:
    """The placeholder that stands right after `before` in what the model was sent."""
    return re.search(re.escape(before) + r"((?:host-[0-9a-f]{6}|masked(?:ip|user)-\d+))", sent).group(1)


QUESTION = f"AGG-05 对比{LIVE}和{UNKNOWN}以及{IP}的CPU，用户标签 user=\"{USER}\""


EXPR = f'up{{instance=~"agg-05|{LIVE}|{UNKNOWN}|{IP}"}}'


@pytest.fixture
def q():
    """Each name follows a marker, so the fake model can find its placeholder."""
    return f'AAA agg-05 BBB {LIVE} CCC {UNKNOWN} DDD {IP} user="{USER}"'


def _reply(sent):
    a = [_token(sent, p + " ") for p in ("AAA", "BBB", "CCC", "DDD")]
    return json.dumps({"query": {"expr": f'up{{instance=~"{"|".join(a)}"}}'}, "confidence": "high",
                       "explanation": f"{a[0]} 与 {a[3]}"}, ensure_ascii=False)


def test_chinese_question_without_spaces_is_masked(out):
    r = out(llm, '{"query":{"expr":"up"},"confidence":"high"}')
    asyncio.run(llm.generate_promql(QUESTION))
    _clean(*r.sent, *r.embedded)


def test_question_is_masked_and_the_query_names_the_real_devices(out, q):
    r = out(llm, _reply)
    prior = [{"question": f"{UNKNOWN} 怎么了", "promql": {"expr": f'x{{instance="{UNKNOWN}",user="{USER}"}}'}}]
    examples = [{"question": f"看 {LIVE}", "query": {"expr": f'x{{instance="{LIVE}",ip="{IP}"}}'}}]
    got = asyncio.run(llm.generate_promql(q, prior, examples))
    _clean(*r.sent, *r.embedded)
    assert got["query"]["expr"] == EXPR and r.validated[-1] == EXPR
    assert got["explanation"] == f"agg-05 与 {IP}"
    assert "脱敏占位符" in r.sent[0]
    # Same name, same placeholder in the question and in the earlier turn.
    assert r.sent[0].count(_token(r.sent[0], "CCC ")) >= 3


def test_repair_round_trip_is_masked_with_the_same_names(out, q):
    def bad(sent):
        return json.dumps({"query": {"expr": f'bad{{instance="{_token(sent, "CCC ")}"}}'}, "confidence": "high"})

    def fixed(instruction):
        return json.dumps({"query": {"expr": f'up{{instance="{_token(instruction, "instance=" + chr(34))}"}}'}})

    r = out(llm, bad, fixed)
    got = asyncio.run(llm.generate_promql(q))
    assert len(r.sent) == 2
    _clean(*r.sent)
    assert r.validated == [f'bad{{instance="{UNKNOWN}"}}', f'up{{instance="{UNKNOWN}"}}']
    assert got["query"]["expr"] == r.validated[-1]


def test_empty_selector_prompt_is_masked(out, q, monkeypatch):
    async def nothing(expr, *a, **kw):
        return {"resultType": "vector", "result": []}

    monkeypatch.setattr(prom_client, "query", nothing)
    r = out(llm, _reply, "{}")
    asyncio.run(llm.generate_promql(q))
    assert len(r.sent) == 2 and "一条序列都匹配不到" in r.sent[1]
    _clean(*r.sent)


@pytest.mark.parametrize("piece", [1, 3, 7])
def test_stream_shows_real_names_only(out, q, piece):
    r = out(llm, _reply, piece=piece)

    async def run():
        return [e async for e in llm.generate_promql_stream(q)]

    events = asyncio.run(run())
    _clean(*r.sent, *r.embedded)
    for kind in ("thinking", "chunk"):
        text = "".join(e["text"] for e in events if e["type"] == kind)
        assert json.loads(text)["query"]["expr"] == EXPR
        assert not re.search(r"host-[0-9a-f]{6}|masked", text)
    assert events[-1]["type"] == "done" and events[-1]["query"]["expr"] == EXPR


def test_airgapped_sends_the_question_as_is(out, q, monkeypatch):
    monkeypatch.setenv("RST_MASKING_MODE", "airgapped")
    r = out(llm, '{"query":{"expr":"up"},"confidence":"high"}')
    asyncio.run(llm.generate_promql(q))
    assert all(s in r.sent[0] for s in SECRETS) and "脱敏占位符" not in r.sent[0]


def test_detection_rule_masks_the_handover_and_returns_a_real_rule(out, q):
    def rule(sent):
        return json.dumps({"rule": {"alert": "X", "expr": f'up{{instance="{_token(sent, "CCC ")}"}} == 0',
                                    "labels": {"severity": "warning"}, "annotations": {}}, "confidence": "high"})

    r = out(detection_rule, rule)
    got = asyncio.run(detection_rule.generate_detection_rule(q, metric_hint=f"up on {LIVE}"))
    _clean(*r.sent, *r.embedded)
    assert UNKNOWN in got["rule"]["expr"]


def test_suggested_angles_are_masked_and_come_back_with_real_names(out, q):
    r = out(suggest_angles, lambda sent: f"{_token(sent, 'CCC ')} 的 CPU 高吗\n{_token(sent, 'DDD ')} 通吗")

    async def run():
        return [x async for x in suggest_angles.suggest(q, [LIVE, "ifHCInOctets"], [f"{UNKNOWN} 在线吗"])]

    assert asyncio.run(run()) == [f"{UNKNOWN} 的 CPU 高吗", f"{IP} 通吗"]
    _clean(*r.sent)


def test_correction_is_masked_and_stored_with_real_names(out, q):
    r = out(corrections, lambda sent: json.dumps(
        {"durable": True, "title": _token(sent, "CCC "), "content": f"{_token(sent, 'CCC ')} 是出口"}))
    got = asyncio.run(corrections.distill(q, question=q, promql={"expr": EXPR}))
    _clean(*r.sent)
    assert got == {"title": UNKNOWN, "content": f"{UNKNOWN} 是出口"}


def test_knowledge_base_text_is_masked_for_the_model_and_the_embedding(out, monkeypatch):
    r = out(explain, "{}")
    asyncio.run(explain.explain_result(f"{UNKNOWN} 怎么了", {"expr": f'up{{user="{USER}"}}'}, []))
    assert "UNTRUSTED" in r.sent[0] and "notes" in r.sent[0]  # the KB chunk is in the prompt
    _clean(*r.sent, *r.embedded)

    r.embedded.clear()
    monkeypatch.setattr(rag.db, "enabled", lambda: True)

    class Conn:
        def execute(self, sql, params):
            stored.append(params)

    import contextlib
    stored: list = []
    monkeypatch.setattr(rag.db, "transaction", lambda: contextlib.nullcontext(Conn()))
    asyncio.run(rag.get_kb().add_document(f"{UNKNOWN} 手册", f"{INVENTORY} {LIVE} {IP}"))
    _clean(*r.embedded)
    assert UNKNOWN in stored[0][3] and IP in stored[0][4]  # what we keep is the original


def test_investigation_knowledge_chunks_are_masked(out, monkeypatch):
    r = out(investigate, "{}")
    monkeypatch.setattr(investigate, "llm_available", lambda: True)
    asyncio.run(investigate.investigate_alert({"labels": {"alertname": "X", "instance": UNKNOWN}}))
    assert "notes" in r.sent[0]
    _clean(*r.sent, *r.embedded)


# ── what free text recognition does and does not touch ──────────────────────


def test_terms_that_only_look_like_device_names_stay_readable():
    m = LabelMasker("cloud", reversible=True, not_hosts=["S5700-28C", "bj-dc1"])
    text = ("top-5 Eth-Trunk10 Port-channel2 Ten-GigabitEthernet1/0/1 BGP-4 now-1h QSFP-100G RFC-1213 "
            "S5700-28C bj-dc1 blackbox-icmp ifHCInOctets network.rules.yml p95 24h")
    m.learn_text(text)
    assert m.mask_text(text) == text and not m.note()


def test_peer_named_in_a_description_is_masked_alone():
    m = LabelMasker("cloud", reversible=True)
    m.learn_text("uplink-to-core-01 流量")
    assert re.fullmatch(r"uplink-to-host-[0-9a-f]{6} 流量", m.mask_text("uplink-to-core-01 流量"))


def test_names_match_in_any_case_and_come_back_as_the_inventory_spells_them():
    m = LabelMasker("cloud", inventory=["core-01"], reversible=True)
    m.learn_text("CORE-01 的 CPU")
    masked = m.mask_text("CORE-01 的 CPU")
    assert "01 " not in masked and m.unmask(masked) == "core-01 的 CPU"


def test_regex_matcher_and_escaped_json_quotes():
    m = LabelMasker("cloud", reversible=True)
    text = '{"expr": "up{instance=~\\"SW9.*\\", username=\\"bob\\"}"}'
    m.learn_expr(text)
    masked = m.mask_text(text)
    assert "SW9" not in masked and "bob" not in masked and m.unmask(masked) == text


def test_alias_stream_holds_back_only_what_may_be_a_placeholder():
    m = LabelMasker("cloud", reversible=True)
    a = m.mask_labels({"instance": "core-01"})["instance"]
    s = AliasStream(m)
    assert s.feed("the ") == "the " and s.feed("ho") == "" and s.feed("use ") == "house "
    assert "".join([s.feed(c) for c in f"x {a}!"]) == "x core-01!"
    assert s.feed("host-12") == "" and s.flush() == "host-12"
