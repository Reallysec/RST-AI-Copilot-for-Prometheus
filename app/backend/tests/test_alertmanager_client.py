# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""alertmanager_client against a mocked Alertmanager v2 API."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend import alertmanager_client as am
from backend import prom_client
from backend.prom_client import SourceConfig, SourceError, SourceUnreachable

CFG = SourceConfig(url="http://am:9093", retries=1, timeout_s=1, name="alertmanager")


@pytest.fixture
def server(monkeypatch):
    state = {"handler": lambda r: httpx.Response(200, json=[]), "seen": []}
    real = httpx.AsyncClient

    def factory(**kw):
        def handle(req):
            state["seen"].append(req)
            return state["handler"](req)

        return real(transport=httpx.MockTransport(handle), **kw)

    monkeypatch.setattr(prom_client.httpx, "AsyncClient", factory)

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(prom_client.asyncio, "sleep", no_sleep)
    return state


@pytest.mark.asyncio
async def test_alerts_with_filters(server):
    server["handler"] = lambda r: httpx.Response(200, json=[{"labels": {"alertname": "LinkDown"}}])
    out = await am.alerts(active=True, silenced=False, filter=['severity="critical"'], cfg=CFG)
    assert out[0]["labels"]["alertname"] == "LinkDown"
    req = server["seen"][0]
    assert req.url.path == "/api/v2/alerts"
    assert req.url.params["active"] == "true" and req.url.params["silenced"] == "false"
    assert req.url.params.get_list("filter") == ['severity="critical"']
    assert "inhibited" not in req.url.params


@pytest.mark.asyncio
async def test_silences_list_and_get(server):
    server["handler"] = lambda r: httpx.Response(200, json=[{"id": "s1"}] if r.url.path.endswith("silences") else {"id": "s1"})
    assert await am.silences(cfg=CFG) == [{"id": "s1"}]
    assert (await am.get_silence("s1", cfg=CFG))["id"] == "s1"
    assert server["seen"][1].url.path == "/api/v2/silence/s1"


@pytest.mark.asyncio
async def test_create_silence_body(server):
    server["handler"] = lambda r: httpx.Response(200, json={"silenceID": "abc"})
    start = datetime(2026, 10, 5, 8, 0, tzinfo=timezone.utc)
    sid = await am.create_silence(
        [{"name": "instance", "value": "core-sw-01"}, {"name": "ifName", "value": "Gi0/.*", "isRegex": True}],
        starts_at=start, duration=timedelta(hours=2), created_by="alice", comment="割接",
        cfg=CFG,
    )
    assert sid == "abc"
    body = json.loads(server["seen"][0].content)
    assert body["startsAt"] == "2026-10-05T08:00:00Z" and body["endsAt"] == "2026-10-05T10:00:00Z"
    assert body["matchers"][1] == {"name": "ifName", "value": "Gi0/.*", "isRegex": True, "isEqual": True}
    assert body["createdBy"] == "alice" and "id" not in body


@pytest.mark.asyncio
@pytest.mark.parametrize("kw", [
    {"matchers": []},
    {"comment": " "},
    {"duration": timedelta(0)},
    {"matchers": [{"name": "", "value": "x"}]},
])
async def test_create_silence_validates_before_sending(server, kw):
    args = {"matchers": [{"name": "a", "value": "b"}], "duration": timedelta(hours=1),
            "created_by": "alice", "comment": "c", **kw}
    with pytest.raises(ValueError):
        await am.create_silence(args.pop("matchers"), cfg=CFG, **args)
    assert server["seen"] == []


@pytest.mark.asyncio
async def test_silence_post_is_not_retried_on_5xx(server):
    server["handler"] = lambda r: httpx.Response(503, text="busy")
    with pytest.raises(SourceUnreachable):
        await am.create_silence([{"name": "a", "value": "b"}], duration=timedelta(hours=1),
                                created_by="x", comment="y", cfg=CFG)
    assert len(server["seen"]) == 1


@pytest.mark.asyncio
async def test_delete_silence_and_404(server):
    server["handler"] = lambda r: httpx.Response(200)
    await am.delete_silence("s/1", cfg=CFG)
    assert server["seen"][0].method == "DELETE"
    assert server["seen"][0].url.raw_path == b"/api/v2/silence/s%2F1"
    server["handler"] = lambda r: httpx.Response(404, json={"message": "silence not found"})
    with pytest.raises(SourceError) as e:
        await am.delete_silence("nope", cfg=CFG)
    assert e.value.status == 404 and "silence not found" in str(e.value)


@pytest.mark.asyncio
async def test_status_and_test_connection(server):
    server["handler"] = lambda r: httpx.Response(200, json={"versionInfo": {"version": "0.27.0"}})
    assert await am.test_connection(CFG) == {"ok": True, "version": "0.27.0"}

    def boom(req):
        raise httpx.ConnectError("refused", request=req)

    server["handler"] = boom
    res = await am.test_connection(CFG)
    assert res["ok"] is False and "cannot connect" in res["error"]


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("ALERTMANAGER_URL", "http://am:9093/")
    monkeypatch.setenv("ALERTMANAGER_USER", "u")
    c = am.config()
    assert c.url == "http://am:9093" and c.user == "u" and c.name == "alertmanager"
