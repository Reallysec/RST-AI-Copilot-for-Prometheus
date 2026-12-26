# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""API-layer tests for /api/state + /api/admin/content via FastAPI TestClient.

Runs the real app (demo mode: no shared secret → endpoints open, license
unactivated). The validation / auth / routing paths need no database; the
CRUD round-trip does, so it uses the `pg` fixture (skipped without
RST_TEST_PG_URL).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

# Demo mode (open) + no license BEFORE importing the app.
os.environ.pop("RST_GATEWAY_SHARED_SECRET", None)
os.environ.pop("RST_ADMIN_TOKEN", None)

@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as c:
        yield c


def test_unknown_state_kind_rejected(client):
    # _check_kind runs before any ES access → 400 without needing ES.
    assert client.get("/api/state/evil").status_code == 400
    assert client.put("/api/state/evil/x", json="v").status_code == 400


def test_content_import_bad_token_rejected(client):
    # Fail-closed signature verification → 400 (admin is open in demo mode).
    r = client.post("/api/admin/content/import", json={"token": "garbage"})
    assert r.status_code == 400


def test_content_status_ok(client):
    r = client.get("/api/admin/content/status")
    assert r.status_code == 200
    assert "active_version" in r.json()


def test_state_roundtrip(client, pg):
    # pref is a personal kind → owner _shared without SSO.
    assert client.put("/api/state/pref/ui_test", json={"k": 1}).json()["ok"] is True
    assert client.get("/api/state/pref/ui_test").json()["value"] == {"k": 1}
    keys = [it["key"] for it in client.get("/api/state/pref").json()["items"]]
    assert "ui_test" in keys
    assert client.delete("/api/state/pref/ui_test").json()["ok"] is True
    assert client.get("/api/state/pref/ui_test").json()["value"] is None


def test_triage_status_is_team_shared(client, pg):
    # Shared kind → owner _team; round-trips independently of SSO identity.
    client.put("/api/state/triage_status/c-test", json="handled")
    items = client.get("/api/state/triage_status").json()["items"]
    assert any(it["key"] == "c-test" and it["value"] == "handled" for it in items)
    client.delete("/api/state/triage_status/c-test")


def test_release_check_asks_now_and_reports_whether_it_got_an_answer(client, monkeypatch):
    from backend import license_state as ls
    from backend import release_store

    offer = {"version": "9.9.9", "manifest_url": "https://x/m", "artifacts": []}
    monkeypatch.setattr(ls, "is_offline", lambda: False)
    monkeypatch.setattr(ls, "_available_release", None)
    monkeypatch.setattr(ls, "_release_checked_at", None)
    monkeypatch.setattr(ls, "_release_attempted", None)
    monkeypatch.setattr(release_store, "latest_content_token", lambda: None)
    monkeypatch.setattr(release_store, "latest_offer", lambda: offer)
    r = client.post("/api/admin/release/check")
    assert r.status_code == 200
    assert r.json()["available"]["version"] == "9.9.9"
    assert r.json()["check_ok"] is True

    def down():
        raise OSError("unreachable")
    monkeypatch.setattr(release_store, "latest_offer", down)
    r = client.post("/api/admin/release/check")
    assert r.json()["check_ok"] is False
    assert r.json()["available"]["version"] == "9.9.9"  # last offer kept
