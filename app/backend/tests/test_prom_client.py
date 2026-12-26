# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""prom_client against a mocked Prometheus (httpx.MockTransport)."""
from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs

import httpx
import pytest

from backend import prom_client
from backend.prom_client import SourceConfig, SourceError, SourceUnreachable

CFG = SourceConfig(url="http://prom:9090", retries=2, timeout_s=1)


def _ok(data):
    return httpx.Response(200, json={"status": "success", "data": data})


@pytest.fixture
def server(monkeypatch):
    """Route requests to `handler`; record every request seen."""
    state = {"handler": lambda r: _ok({}), "seen": [], "client_kwargs": []}
    real = httpx.AsyncClient

    def factory(**kw):
        state["client_kwargs"].append(kw)

        def handle(req):
            state["seen"].append(req)
            return state["handler"](req)

        return real(transport=httpx.MockTransport(handle), **kw)

    monkeypatch.setattr(prom_client.httpx, "AsyncClient", factory)

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(prom_client.asyncio, "sleep", no_sleep)
    return state


def _form(req: httpx.Request) -> dict:
    return {k: v for k, v in parse_qs(req.content.decode()).items()}


@pytest.mark.asyncio
async def test_query_posts_form_and_unwraps(server):
    server["handler"] = lambda r: _ok({"resultType": "vector", "result": []})
    out = await prom_client.query('up{job="snmp"}', time=1700000000, cfg=CFG)
    assert out == {"resultType": "vector", "result": []}
    req = server["seen"][0]
    assert req.method == "POST" and req.url.path == "/api/v1/query"
    assert _form(req) == {"query": ['up{job="snmp"}'], "time": ["1700000000.000"]}


@pytest.mark.asyncio
async def test_query_range_params(server):
    server["handler"] = lambda r: _ok({"resultType": "matrix", "result": []})
    await prom_client.query_range("rate(ifHCInOctets[5m])", 100, 200, "1m", cfg=CFG)
    f = _form(server["seen"][0])
    assert f["start"] == ["100.000"] and f["end"] == ["200.000"] and f["step"] == ["1m"]


@pytest.mark.asyncio
@pytest.mark.parametrize("call,path", [
    (lambda: prom_client.series(["up"], cfg=CFG), "/api/v1/series"),
    (lambda: prom_client.labels(cfg=CFG), "/api/v1/labels"),
    (lambda: prom_client.label_values("job", cfg=CFG), "/api/v1/label/job/values"),
    (lambda: prom_client.metadata("up", cfg=CFG), "/api/v1/metadata"),
    (lambda: prom_client.targets("active", cfg=CFG), "/api/v1/targets"),
    (lambda: prom_client.rules("alert", cfg=CFG), "/api/v1/rules"),
    (lambda: prom_client.tsdb_status(cfg=CFG), "/api/v1/status/tsdb"),
    (lambda: prom_client.buildinfo(cfg=CFG), "/api/v1/status/buildinfo"),
])
async def test_read_endpoints_hit_the_right_path(server, call, path):
    await call()
    assert server["seen"][0].method == "GET" and server["seen"][0].url.path == path


@pytest.mark.asyncio
async def test_series_repeats_match(server):
    server["handler"] = lambda r: _ok([])
    await prom_client.series(["up", "ifOperStatus"], start=1, end=2, cfg=CFG)
    assert server["seen"][0].url.params.get_list("match[]") == ["up", "ifOperStatus"]


@pytest.mark.asyncio
async def test_alerts_unwraps_list(server):
    server["handler"] = lambda r: _ok({"alerts": [{"labels": {"alertname": "LinkDown"}}]})
    assert (await prom_client.alerts(cfg=CFG))[0]["labels"]["alertname"] == "LinkDown"


@pytest.mark.asyncio
async def test_api_error_is_a_source_error_not_retried(server):
    server["handler"] = lambda r: httpx.Response(
        400, json={"status": "error", "errorType": "bad_data", "error": "parse error at char 3"})
    with pytest.raises(SourceError) as e:
        await prom_client.query("up{", cfg=CFG)
    assert not isinstance(e.value, SourceUnreachable)
    assert e.value.error_type == "bad_data" and "parse error" in str(e.value)
    assert len(server["seen"]) == 1


@pytest.mark.asyncio
async def test_503_is_retried_then_succeeds(server):
    replies = iter([httpx.Response(503, text="busy"), httpx.Response(502, text="gw"),
                    _ok({"version": "2.53.0"})])
    server["handler"] = lambda r: next(replies)
    assert (await prom_client.buildinfo(cfg=CFG))["version"] == "2.53.0"
    assert len(server["seen"]) == 3


@pytest.mark.asyncio
async def test_connect_error_exhausts_retries(server):
    def boom(req):
        raise httpx.ConnectError("refused", request=req)

    server["handler"] = boom
    with pytest.raises(SourceUnreachable, match="cannot connect"):
        await prom_client.buildinfo(cfg=CFG)
    assert len(server["seen"]) == CFG.retries + 1


@pytest.mark.asyncio
async def test_unconfigured_url_is_unreachable(server):
    with pytest.raises(SourceUnreachable, match="not configured"):
        await prom_client.buildinfo(cfg=SourceConfig(url=""))
    assert server["seen"] == []


@pytest.mark.asyncio
async def test_401_html_is_a_source_error(server):
    server["handler"] = lambda r: httpx.Response(401, text="<html>no</html>")
    with pytest.raises(SourceError) as e:
        await prom_client.buildinfo(cfg=CFG)
    assert e.value.status == 401 and not isinstance(e.value, SourceUnreachable)


@pytest.mark.asyncio
async def test_bearer_wins_over_basic(server):
    cfg = CFG.with_overrides(user="u", password="p", bearer_token="tok")
    await prom_client.buildinfo(cfg=cfg)
    assert server["seen"][0].headers["authorization"] == "Bearer tok"


@pytest.mark.asyncio
async def test_basic_auth_and_tls_switch(server):
    cfg = CFG.with_overrides(user="u", password="p", verify_tls=False)
    await prom_client.buildinfo(cfg=cfg)
    expected = "Basic " + base64.b64encode(b"u:p").decode()
    assert server["seen"][0].headers["authorization"] == expected
    assert server["client_kwargs"][0]["verify"] is False


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_URL", "https://prom.corp/")
    monkeypatch.setenv("PROMETHEUS_BEARER_TOKEN", "t")
    monkeypatch.setenv("RST_PROMETHEUS_VERIFY_TLS", "false")
    monkeypatch.setenv("RST_PROMETHEUS_TIMEOUT_S", "7")
    monkeypatch.setenv("RST_PROMETHEUS_RETRIES", "0")
    c = prom_client.config()
    assert (c.url, c.bearer_token, c.verify_tls, c.timeout_s, c.retries) == (
        "https://prom.corp", "t", False, 7.0, 0)


# ───────────────────────────── validate ─────────────────────────────


@pytest.mark.asyncio
async def test_validate_ok_returns_formatted(server):
    server["handler"] = lambda r: _ok("sum(up)")
    assert await prom_client.validate("sum( up )", cfg=CFG) == {
        "ok": True, "error": None, "unverified": False, "formatted": "sum(up)"}


@pytest.mark.asyncio
async def test_validate_reports_parse_error(server):
    server["handler"] = lambda r: httpx.Response(
        400, json={"status": "error", "errorType": "bad_data", "error": "unexpected end of input"})
    v = await prom_client.validate("sum(", cfg=CFG)
    assert v["ok"] is False and "unexpected end" in v["error"]


@pytest.mark.asyncio
async def test_validate_falls_back_to_query_on_old_prometheus(server):
    def handler(req):
        if req.url.path.endswith("format_query"):
            return httpx.Response(404, text="404 page not found")
        return _ok({"resultType": "vector", "result": []})

    server["handler"] = handler
    v = await prom_client.validate("up", cfg=CFG)
    assert v["ok"] is True and v["unverified"] is False
    assert [r.url.path for r in server["seen"]] == ["/api/v1/format_query", "/api/v1/query"]


@pytest.mark.asyncio
async def test_validate_unreachable_is_unverified(server):
    def boom(req):
        raise httpx.ConnectError("refused", request=req)

    server["handler"] = boom
    v = await prom_client.validate("up", cfg=CFG.with_overrides(retries=0))
    assert v == {"ok": True, "error": None, "unverified": True, "formatted": None}


@pytest.mark.asyncio
async def test_validate_empty():
    assert (await prom_client.validate("  ", cfg=CFG))["ok"] is False


@pytest.mark.asyncio
async def test_test_connection_reports_version_or_error(server):
    server["handler"] = lambda r: _ok({"version": "2.53.0"})
    assert await prom_client.test_connection(CFG) == {"ok": True, "version": "2.53.0"}
    server["handler"] = lambda r: httpx.Response(401, text="nope")
    res = await prom_client.test_connection(CFG)
    assert res["ok"] is False and res["status"] == 401
