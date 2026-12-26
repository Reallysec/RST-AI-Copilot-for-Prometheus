# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Enterprise integration gates (the other Enterprise features: test_editions.py),
enforced here in the gateway:

  * sso_oidc          — forward-auth SSO in auth.sso_enabled
  * llm_failover      — multi-provider automatic fallback in LLMRouter

What needs the modules themselves is in tests/ee (audit forwarding, SSO, failover,
offline activation).
The runtime gates use ``premium_entitled`` — an install without
an Enterprise license is gated; the trial carries every Enterprise feature. """
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import auth, feature_unlock, license_state, llm_router  # noqa: E402

# Who decides what is licensed: ee/licensing, or the core itself without ee/.
_LICENSE = feature_unlock.load_ee("licensing") or license_state


# ───────────────────────── sso_oidc ─────────────────────────


def test_sso_disabled_without_entitlement(monkeypatch):
    monkeypatch.setenv("RST_SSO_ENABLED", "1")
    monkeypatch.setattr(_LICENSE, "premium_entitled", lambda _f: False)
    assert auth.sso_enabled() is False


def test_sso_off_stays_off_regardless_of_entitlement(monkeypatch):
    monkeypatch.delenv("RST_SSO_ENABLED", raising=False)
    monkeypatch.setattr(_LICENSE, "premium_entitled", lambda _f: True)
    assert auth.sso_enabled() is False


# ───────────────────────── llm_failover ─────────────────────────


def _router_with(n_enabled):
    provs = [SimpleNamespace(id=f"p{i}", enabled=True) for i in range(n_enabled)]
    return llm_router.LLMRouter(provs, strategy="failover")


def test_failover_truncated_to_one_without_entitlement(monkeypatch):
    monkeypatch.setattr(_LICENSE, "premium_entitled", lambda _f: False)
    r = _router_with(3)
    active = r._active_providers()
    assert [p.id for p in active] == ["p0"]


def test_single_provider_never_hits_the_gate(monkeypatch):
    """One provider can't fail over anyway — don't even consult the licence."""
    called = False

    def _spy(_f):
        nonlocal called
        called = True
        return False

    monkeypatch.setattr(_LICENSE, "premium_entitled", _spy)
    r = _router_with(1)
    assert len(r._active_providers()) == 1
    assert called is False


# ───────────────────────── SSO licence lapse ─────────────────────────


_REAL_SESSION_VALID = auth.session_valid
_REAL_SESSION_IDENTITY = auth.session_identity


@pytest.fixture
def sso_install(monkeypatch):
    """docker-compose.sso.yml: SSO enforced, shared secret, local admin password set."""
    from fastapi.testclient import TestClient

    from backend import main, session_auth

    # conftest pretends every request is signed in; this is about the real gate.
    monkeypatch.setattr(auth, "session_valid", _REAL_SESSION_VALID)
    monkeypatch.setattr(auth, "session_identity", _REAL_SESSION_IDENTITY)
    monkeypatch.setenv("RST_SSO_ENABLED", "true")
    monkeypatch.setenv("RST_SSO_ENFORCE", "true")
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    monkeypatch.setenv("RST_RBAC_ADMIN_GROUPS", "netops-admins")
    monkeypatch.setenv("RST_ADMIN_PASSWORD_HASH", session_auth.hash_password("local-pass-1"))
    session_auth._reset_throttle_for_tests()
    return TestClient(main.app, headers={"X-RST-Gateway-Token": "s3cret"})


_LOCAL_LOGIN = {"username": "admin", "password": "local-pass-1"}


def test_a_lapsed_licence_falls_back_to_password_login(sso_install, monkeypatch):
    """It used to lock everyone out: SSO headers were no longer trusted, yet a
    verified SSO identity was still required, on the login endpoint too."""
    monkeypatch.setattr(_LICENSE, "premium_entitled", lambda _f: False)

    # Still closed to anyone without the local password, IdP headers included.
    spoof = {"X-Forwarded-User": "a@example.com", "X-Forwarded-Groups": "netops-admins"}
    r = sso_install.get("/api/settings", headers=spoof)
    assert r.status_code == 401
    assert r.json()["code"] != "sso_identity_required"

    r = sso_install.post("/api/auth/login", json=_LOCAL_LOGIN)
    assert r.status_code == 200
    assert sso_install.get("/api/me").json()["is_admin"] is True


def test_a_build_without_sso_ignores_identity_headers(sso_install, monkeypatch):
    """The open source tree has no SSO module. Even with the SSO variables set and
    a license that names the feature, no identity header is read and password
    login stays on."""
    monkeypatch.setattr(_LICENSE, "premium_entitled", lambda _f: True)
    monkeypatch.setattr(feature_unlock, "load_ee", lambda _m: None)
    monkeypatch.setenv("RST_TRUSTED_USER_HEADER", "x-remote-user")
    spoof = {"X-Forwarded-User": "a@example.com", "X-Forwarded-Groups": "netops-admins",
             "X-Remote-User": "admin"}
    assert sso_install.get("/api/settings", headers=spoof).status_code == 401
    assert sso_install.get("/api/me", headers=spoof).json()["is_admin"] is False
    assert sso_install.post("/api/auth/login", json=_LOCAL_LOGIN).status_code == 200
