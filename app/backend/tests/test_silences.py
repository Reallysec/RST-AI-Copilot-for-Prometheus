# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Silences: create (explicit matchers / from an alert), expire, list — createdBy
is the signed-in user, every write is audited, viewers are refused."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import auth, main, session_auth  # noqa: E402
from backend import silences_routes as sr  # noqa: E402
from test_triage import am_alert  # noqa: E402


@pytest.fixture
def am(monkeypatch):
    calls = {"create": [], "delete": []}

    async def alerts(**_):
        return [am_alert("f1", "InterfaceDown", "sw-01", prometheus="lab/p", ifName="Gi0/1")]

    async def create(matchers, **kw):
        calls["create"].append((matchers, kw))
        return "s-1"

    async def delete(sid, **_):
        calls["delete"].append(sid)

    async def silences(**_):
        return [{"id": "s-1", "status": {"state": "active"}, "startsAt": "2026-10-05T10:00:00Z"},
                {"id": "s-0", "status": {"state": "expired"}, "startsAt": "2026-10-04T10:00:00Z"}]
    for n, f in (("alerts", alerts), ("create_silence", create), ("delete_silence", delete),
                 ("silences", silences)):
        monkeypatch.setattr(sr.am, n, f)
    return calls


@pytest.fixture
def events(monkeypatch):
    out = []

    async def fake_write(action, **kw):
        out.append((action, kw))
    monkeypatch.setattr("backend.audit.write_event", fake_write)
    return out


def test_silence_from_alert_uses_its_labels_and_the_user(am, events):
    c = TestClient(main.app)
    r = c.post("/api/silences", json={"fingerprint": "f1", "duration_hours": 4,
                                      "comment": "割接", "matchers": None})
    assert r.status_code == 200, r.text
    matchers, kw = am["create"][0]
    names = {m["name"] for m in matchers}
    assert names == {"alertname", "instance", "severity", "ifName"}  # replica label dropped
    assert kw["created_by"] == session_auth.username()
    assert kw["duration"].total_seconds() == 4 * 3600
    assert events[0][0] == "silence_create" and events[0][1]["index"] == "s-1"


def test_explicit_matchers_expire_and_list(am, events):
    c = TestClient(main.app)
    r = c.post("/api/silences", json={"matchers": [{"name": "instance", "value": "sw-.*",
                                                    "isRegex": True}], "comment": "x"})
    assert r.json()["silenceID"] == "s-1"
    assert am["create"][0][1]["duration"].total_seconds() == 2 * 3600  # default
    assert c.delete("/api/silences/s-1").json() == {"ok": True}
    assert am["delete"] == ["s-1"]
    assert [e[0] for e in events] == ["silence_create", "silence_expire"]
    assert [s["id"] for s in c.get("/api/silences?state=active").json()["silences"]] == ["s-1"]


def test_bad_input_and_unknown_alert(am, events):
    c = TestClient(main.app)
    assert c.post("/api/silences", json={"comment": "x"}).status_code == 400
    assert c.post("/api/silences", json={"fingerprint": "nope", "comment": "x"}).status_code == 404
    assert c.post("/api/silences", json={"matchers": [{"name": "a", "value": "b"}]}).status_code == 422


def test_viewer_cannot_silence(am, monkeypatch):
    monkeypatch.setattr(auth, "effective_role", lambda request: "viewer")
    c = TestClient(main.app)
    assert c.post("/api/silences", json={"fingerprint": "f1", "comment": "x"}).status_code == 403
    assert c.delete("/api/silences/s-1").status_code == 403
    assert c.post("/api/alert-rules/rollback", json={"version": 1}).status_code == 403
    assert c.get("/api/silences").status_code == 200
