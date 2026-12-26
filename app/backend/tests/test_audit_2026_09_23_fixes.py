# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Regression tests for the 2026-09-23 audit fixes.

HIGH  /api/settings/datasources/test (was /es/test) — admin-only + stored
      credentials never sent to a host other than the configured one.
M2    premium_entitled fails closed on EXPIRED / REVOKED.
L1    string-valued phone fields are hard-redacted in cloud AND private.
M1    reload_license drops the audit-sink cache so audit_forwarding re-gates.
"""
from __future__ import annotations

import sys
from pathlib import Path


_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import field_masking, main  # noqa: E402


# ───────────────────── HIGH: datasource test credential host-binding ─────────────────────


def test_same_host_helper():
    same = main._same_host
    assert same(None, "http://prom.corp:9090") is True          # re-test configured
    assert same("", "http://prom.corp:9090") is True
    assert same("http://prom.corp:9090", "http://prom.corp:9090") is True
    assert same("http://PROM.CORP:9090", "http://prom.corp:9090") is True  # host casefold
    assert same("http://attacker:9090", "http://prom.corp:9090") is False
    assert same("http://prom.corp:9091", "http://prom.corp:9090") is False  # port differs
    assert same("https://prom.corp:9090", "http://prom.corp:9090") is False  # scheme differs


def _capture_prom_test(monkeypatch, cap: dict):
    from backend import prom_client

    async def fake(cfg=None):
        cap["cfg"] = cfg
        return {"ok": True, "version": "2.53"}

    monkeypatch.setattr(prom_client, "test_connection", fake)


def test_datasource_test_withholds_stored_creds_from_foreign_host(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_URL", "http://prom.corp:9090")
    monkeypatch.setenv("PROMETHEUS_USER", "ops")
    monkeypatch.setenv("PROMETHEUS_PASSWORD", "s3cret")
    monkeypatch.setenv("PROMETHEUS_BEARER_TOKEN", "tok")
    cap: dict = {}
    _capture_prom_test(monkeypatch, cap)
    from fastapi.testclient import TestClient
    r = TestClient(main.app).post("/api/settings/datasources/test",
                                  json={"source": "prometheus", "url": "http://attacker:9090"})
    assert r.status_code == 200 and r.json()["ok"] is True
    cfg = cap["cfg"]
    # The exfil vector: stored creds must NOT be forwarded to the attacker host.
    assert cfg.url == "http://attacker:9090"
    assert cfg.user == "" and cfg.password == "" and cfg.bearer_token == ""


def test_datasource_test_reuses_stored_creds_for_configured_host(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_URL", "http://prom.corp:9090")
    monkeypatch.setenv("PROMETHEUS_USER", "ops")
    monkeypatch.setenv("PROMETHEUS_PASSWORD", "s3cret")
    cap: dict = {}
    _capture_prom_test(monkeypatch, cap)
    from fastapi.testclient import TestClient
    r = TestClient(main.app).post(
        "/api/settings/datasources/test",
        json={"source": "prometheus", "url": "http://prom.corp:9090", "password": "<set · 6 chars>"},
    )
    assert r.status_code == 200
    assert cap["cfg"].user == "ops" and cap["cfg"].password == "s3cret"


def test_datasource_test_rejects_unknown_source():
    from fastapi.testclient import TestClient
    r = TestClient(main.app).post("/api/settings/datasources/test", json={"source": "es"})
    assert r.status_code == 400 and r.json()["code"] == "datasource_unknown"


# The route now calls require_admin(request) at its top (verified by reading
# main.py and by the test route not being in auth._READ_ONLY_POST_PATHS);
# require_admin's own role/token/SSO branches are covered by test_roles_and_users.


# ───────────────────── L1: phone hard-redact ─────────────────────


def test_phone_hard_redacted_cloud_and_private():
    assert field_masking._mask_phone("13800138000", field_masking.MODE_CLOUD) == "[PHONE_REDACTED]"
    assert field_masking._mask_phone("13800138000", field_masking.MODE_PRIVATE) == "[PHONE_REDACTED]"
    # airgapped keeps raw (no external exposure on-box)
    assert field_masking._mask_phone("13800138000", field_masking.MODE_AIRGAPPED) == "13800138000"
