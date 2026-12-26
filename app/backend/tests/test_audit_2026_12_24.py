# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Pre-release security audit: one regression per finding.

  - device names and IPs reached the model unmasked (triage, platform check, explained
    queries, knowledge-base lookups, names inside free text);
  - a query could return more data than the gateway has memory for;
  - behind oauth2-proxy every user looked like one IP address;
  - an open alert stream outlived the session; readers saw where the models live.
"""
from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import (alerts_routes, auth, explain, investigate, llm_router, main, preflight,
                     prom_client, triage, user_state)
from backend.api_errors import ApiError
from backend.field_masking import LabelMasker
from backend.network import store
from backend.platform_ops import interpret

HOST, IP = "core-01.corp.example", "10.1.2.3"


class _Router:
    """Records what is sent to the model."""

    def __init__(self, reply: str = "{}"):
        self.sent, self.reply = "", reply

    async def chat_completion(self, messages, **_kw):
        # the system prompts are fixed text with example names in them
        self.sent += "\n".join(m["content"] for m in messages if m["role"] == "user")
        reply = self.reply(self.sent) if callable(self.reply) else self.reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))]), None


@pytest.fixture
def model(monkeypatch):
    """Cloud masking, an inventory of two devices, and no database."""
    monkeypatch.setenv("RST_MASKING_MODE", "cloud")
    looked_up: list[str] = []

    async def no_kb(query, top_k=3):
        looked_up.append(query)
        return []

    monkeypatch.setattr("backend.rag.retrieve_sources", no_kb)
    monkeypatch.setattr(investigate, "retrieve_sources", no_kb)

    async def masker():
        return LabelMasker(inventory=["agg-05.corp.example", HOST])

    for mod in (triage, explain, interpret, investigate):
        monkeypatch.setattr(mod, "label_masker", masker)

    def use(mod, reply="{}"):
        r = _Router(reply)
        monkeypatch.setattr(mod, "get_router", lambda: r)
        r.looked_up = looked_up
        return r

    return use


def _clean(*texts: str) -> None:
    for text in texts:
        for secret in (HOST, "core-01", "agg-05", IP):
            assert secret not in text, f"{secret} in {text[:2000]}"


def test_masker_finds_names_in_free_text():
    m = LabelMasker("cloud", inventory=["agg-05.corp.example", "switch.corp.example"])
    row = {"lldpRemSysName": "edge-09.corp.example", "ifAlias": "to-agg-05 via edge-09, a switch"}
    m.learn_deep(row)
    out = m.mask_obj(row)
    assert "agg-05" not in out["ifAlias"] and "edge-09" not in str(out)
    assert "a switch" in out["ifAlias"]  # an ordinary word stays
    assert m.unmask(out) == row


def test_masker_finds_names_in_expressions():
    m = LabelMasker("cloud")
    text = f'found duplicate series {{instance="{HOST}:9116", ip="{IP}"}}'
    m.learn_deep(text)
    _clean(m.mask_text(text))


def test_triage_masks_device_names(model, monkeypatch):
    monkeypatch.setattr(triage, "llm_available", lambda: True)

    async def ctx(_instances):
        return {}

    monkeypatch.setattr(triage, "device_context", ctx)

    def reply(sent):
        cid = re.search(r'"cluster_id": "([^"]+)"', sent).group(1)
        alias = "host-" + sent.split("host-")[1][:6]
        return json.dumps({"clusters": [{"cluster_id": cid, "severity": "critical", "priority_rank": 1,
                                         "recommendation": f"check {alias}"}]})

    r = model(triage, reply)
    out = asyncio.run(triage.triage_alerts([{
        "labels": {"alertname": "NetworkInterfaceDown", "instance": HOST, "severity": "critical"},
        "annotations": {"summary": f"{HOST} ({IP}) lost its uplink to-agg-05"},
        "startsAt": "2026-12-24T00:00:00Z", "status": {"state": "active"}, "fingerprint": "f"}]))
    assert r.sent
    _clean(r.sent)
    assert out["clusters"][0]["scored"] and "core-01" in out["clusters"][0]["recommendation"]


def test_platform_check_masks_device_names(model):
    r = model(interpret, '{"conclusion": "ok", "actions": []}')
    asyncio.run(interpret.interpret({"checks": [
        {"title": "targets", "verdict": "fail", "summary": f"{HOST} is down: dial {IP}",
         "details": [{"instance": HOST}]}]}))
    _clean(r.sent, *r.looked_up)


def test_explained_query_masks_the_expression_and_the_lookup(model):
    r = model(explain)
    series = [{"metric": {"instance": HOST}, "value": [0, "1"]}]
    asyncio.run(explain.explain_result(f"why is {HOST} down", {"expr": f'up{{instance="{HOST}",ip="{IP}"}}'}, series))
    asyncio.run(explain.explain_series({"metric": {"instance": HOST, "ip": IP}, "value": [0, "1"]}))
    _clean(r.sent, *r.looked_up)


def test_knowledge_lookup_for_an_alert_is_masked(model):
    r = model(investigate)
    asyncio.run(investigate.kb_for_alert(
        {"labels": {"alertname": "X", "instance": HOST}, "annotations": {"summary": f"{HOST} {IP} down"}},
        LabelMasker("cloud")))
    assert r.looked_up
    _clean(*r.looked_up)


def test_oversized_answer_is_refused(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_URL", "http://prom:9090")
    monkeypatch.setattr(prom_client, "_MAX_RESPONSE_BYTES", 1000)
    real, size = httpx.AsyncClient, {"n": 10}
    body = lambda: json.dumps({"status": "success", "data": {"x": "y" * size["n"]}})  # noqa: E731
    monkeypatch.setattr(prom_client.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=body())), **kw))
    assert asyncio.run(prom_client.query("up"))["x"]
    size["n"] = 5000
    with pytest.raises(prom_client.SourceError, match="narrow the query"):
        asyncio.run(prom_client.query("up"))


def _req(xff: str):
    return SimpleNamespace(headers={"x-forwarded-for": xff, auth.SHARED_SECRET_HEADER: "s3cret"},
                           client=SimpleNamespace(host="172.18.0.5"))


def test_client_ip_behind_oauth2_proxy(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    monkeypatch.setenv("RST_SSO_ENABLED", "true")
    assert auth.client_ip_from_request(_req("203.0.113.9, 172.18.0.2")) == "203.0.113.9"
    assert auth.client_ip_from_request(_req("203.0.113.9")) == "203.0.113.9"
    monkeypatch.delenv("RST_SSO_ENABLED")
    assert auth.client_ip_from_request(_req("6.6.6.6, 203.0.113.9")) == "203.0.113.9"


def test_non_ascii_token_is_refused_not_a_500(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    monkeypatch.setenv("RST_ADMIN_TOKEN", "t0ken")
    c = TestClient(main.app, raise_server_exceptions=False)
    assert c.get("/api/llm/providers", headers={"X-RST-Gateway-Token": b"\xe9"}).status_code == 401
    assert not auth._has_admin_token(SimpleNamespace(headers={auth.ADMIN_TOKEN_HEADER: "\xe9"}))


def test_api_description_is_not_published():
    c = TestClient(main.app)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert "openapi" not in c.get(path).text.lower()


def test_stream_ends_with_the_session(monkeypatch):
    signed_in = {"v": True}
    monkeypatch.setattr(alerts_routes, "_SSE_PING_SECONDS", 0.01)
    monkeypatch.setattr(alerts_routes, "still_signed_in", lambda _r: signed_in["v"])

    async def connected():
        return False

    async def run():
        resp = await alerts_routes.stream_alerts(SimpleNamespace(is_disconnected=connected))
        it = resp.body_iterator
        assert "connected" in await anext(it) and "ping" in await anext(it)
        signed_in["v"] = False
        return [chunk async for chunk in it]

    assert len(asyncio.run(asyncio.wait_for(run(), 5))) <= 1


def test_readers_do_not_see_where_the_models_live(monkeypatch):
    r = llm_router.LLMRouter([llm_router.Provider(id="a", base_url="http://10.0.0.7/v1", api_key="sk-abcd1234",
                                                  model="m")])
    r._providers[0].last_error = "connect to 10.0.0.7 failed"
    monkeypatch.setattr(main.llm_router, "get_router", lambda: r)
    for admin in (True, False):
        monkeypatch.setattr(main, "is_admin", lambda _r, a=admin: a)
        out = asyncio.run(main.llm_providers_status(None))
        assert out["providers"][0]["model"] == "m"
        assert ("10.0.0.7" in str(out)) is admin and ("1234" in str(out)) is admin


def test_concurrent_readiness_checks_share_one_probe(monkeypatch):
    calls = []

    async def slow():
        calls.append(1)
        await asyncio.sleep(0.05)

    async def db_ok():
        return "ok"

    monkeypatch.setattr(preflight, "check_datasources", slow)
    monkeypatch.setattr(preflight, "check_db", db_ok)

    async def run():
        await asyncio.gather(*(preflight.probe() for _ in range(20)))
        assert len(calls) == 1
        await preflight.probe()  # the next one is fresh, not cached
        assert len(calls) == 2

    asyncio.run(run())


def test_personal_state_is_limited(monkeypatch):
    monkeypatch.setattr(user_state.db, "enabled", lambda: True)
    monkeypatch.setattr(user_state, "_MAX_PERSONAL_KEYS", 3)
    rows, wrote = {"n": 2}, []

    async def arow(_sql, _p):
        return rows

    async def arun(_sql, p):
        wrote.append(p)

    monkeypatch.setattr(user_state.db, "arow", arow)
    monkeypatch.setattr(user_state.db, "arun", arun)
    asyncio.run(user_state.put("u", "pref", "k", {"a": 1}, "u"))
    assert len(wrote) == 1
    with pytest.raises(ApiError):
        asyncio.run(user_state.put("u", "pref", "k", "x" * (1024 * 1024 + 1), "u"))
    rows["n"] = 3
    with pytest.raises(ApiError):
        asyncio.run(user_state.put("u", "pref", "k2", 1, "u"))
    assert len(wrote) == 1


def test_inventory_csv_cells_are_not_formulas(monkeypatch):
    evil = '=HYPERLINK("http://x","y")'
    monkeypatch.setattr(store, "list_devices", lambda: [{"instance": "sw1", "site": evil, "rack": "A-1"}])
    text = store.export_csv()
    assert "'=HYPERLINK" in text and "'A-1" not in text
    assert store.parse_csv(text)[0][0]["site"] == evil
