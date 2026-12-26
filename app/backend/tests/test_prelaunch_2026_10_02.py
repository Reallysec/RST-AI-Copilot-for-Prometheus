# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""2026-10-02 上线前审计：请求体上限、XFF 只信经 Caddy 来的请求、外发告警里的链接。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend import main  # noqa: E402
from backend.auth import client_ip_from_request  # noqa: E402
from backend.notify import payload  # noqa: E402
from backend.rate_limit import RateLimitMiddleware  # noqa: E402


# ── request body limit ─────────────────────────────────────────────────────

def test_oversized_body_rejected_before_parsing():
    big = b"x" * (main.MAX_REQUEST_BODY_BYTES + 1)
    r = TestClient(main.app).post(
        "/api/auth/login", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert r.json()["code"] == "body_too_large"


def test_oversized_chunked_body_rejected():
    def _chunks():
        chunk = b"x" * (1024 * 1024)
        for _ in range(main.MAX_REQUEST_BODY_BYTES // len(chunk) + 1):
            yield chunk
    r = TestClient(main.app).post(
        "/api/auth/login", content=_chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_normal_body_still_reaches_the_route():
    r = TestClient(main.app).post("/api/auth/login", json={"username": "x", "password": "y"})
    assert r.status_code != 413


def test_small_chunked_body_is_replayed_intact():
    r = TestClient(main.app).post(
        "/api/auth/login", content=iter([b'{"username":', b'"x","password":"y"}']),
        headers={"content-type": "application/json"})
    assert r.status_code not in (413, 422)


# ── X-Forwarded-For only from the proxy ────────────────────────────────────

def _req(headers: dict[str, str]) -> Request:
    return Request({
        "type": "http", "method": "GET", "path": "/", "client": ("10.0.0.9", 1234),
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    })


def test_xff_ignored_without_gateway_secret(monkeypatch):
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    assert client_ip_from_request(_req({"X-Forwarded-For": "1.2.3.4"})) == "10.0.0.9"
    assert RateLimitMiddleware._client_ip(_req({"X-Forwarded-For": "1.2.3.4"})) == "10.0.0.9"


def test_xff_ignored_with_wrong_gateway_secret(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    h = {"X-Forwarded-For": "1.2.3.4", "X-RST-Gateway-Token": "nope"}
    assert client_ip_from_request(_req(h)) == "10.0.0.9"
    assert RateLimitMiddleware._client_ip(_req(h)) == "10.0.0.9"


def test_xff_honoured_from_caddy(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    h = {"X-Forwarded-For": "6.6.6.6, 1.2.3.4", "X-RST-Gateway-Token": "s3cret"}
    assert client_ip_from_request(_req(h)) == "1.2.3.4"
    assert RateLimitMiddleware._client_ip(_req(h)) == "1.2.3.4"


# ── links in outbound alerts ───────────────────────────────────────────────

def test_alert_links_off_the_allowlist_are_defanged(monkeypatch):
    monkeypatch.setenv("GRAFANA_PUBLIC_URL", "https://grafana.corp:3000")
    ev = payload.from_finding({
        "severity": "warning", "title": "go to http://evil.example/x",
        "summary": "reset at https://evil.example/login, see https://grafana.corp:3000/d/x",
        "recommended_actions": ["open https://rst.corp/v2/triage"],
    }, base_url="https://rst.corp")
    text = " ".join([ev.subject, ev.heading] + [v for _, v in ev.fields])
    assert "evil.example" not in text and "http://evil" not in text
    assert "hxxps://evil[.]example/login" in text
    assert "https://grafana.corp:3000/d/x" in text
    assert "https://rst.corp/v2/triage" in text


@pytest.mark.parametrize("channel", ["feishu", "dingtalk", "wecom", "webhook"])
def test_rendered_im_cards_carry_no_foreign_link(channel):
    from backend.notify import channels
    ev = payload.from_finding({"severity": "warning", "summary": "click https://evil.example/a"})
    assert "https://evil.example" not in str(channels.render(channel, ev))
