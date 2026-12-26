# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Edition matrix + product identity: defined once, used consistently.

editions.py is the only place feature IDs are defined; the frontend mirrors it
in src/lib/features.ts. These tests fail when another module (or another
port stream at merge time) gates on an ID the matrix does not know, or when
the Elastic product ID creeps back in.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import editions, feature_unlock, license_state, product

_APP = Path(__file__).resolve().parents[2]
_BACKEND = _APP / "backend"
_FRONTEND = _APP / "frontend" / "src"


def _code_files():
    for p in _BACKEND.rglob("*.py"):
        if "tests" not in p.parts and "__pycache__" not in p.parts:
            yield p
    for p in _FRONTEND.rglob("*"):
        if p.suffix in (".ts", ".tsx") and ".test." not in p.name:
            yield p


def test_frontend_mirror_matches_backend_matrix():
    src = (_FRONTEND / "lib" / "features.ts").read_text(encoding="utf-8")

    def ids(const: str) -> tuple[str, ...]:
        body = re.search(rf"{const} = \[(.*?)\]", src, re.S).group(1)
        return tuple(re.findall(r"'([a-z_]+)'", body))

    assert ids("ENTERPRISE_FEATURES") == editions.ENTERPRISE_FEATURES


_GATE_PATTERNS = (
    r"""(?:entitled|premium_entitled|has_feature)\(\s*["']([a-z_]+)["']""",
    r"""\bFEATURE\s*=\s*["']([a-z_]+)["']""",
    r"""\bfeature[:=]\s*["']([a-z_]+)["']""",
    r"""\bcan\(\s*'([a-z_]+)'""",
)


def test_every_gated_feature_id_is_in_the_matrix():
    known = set(editions.ENTERPRISE_FEATURES)
    unknown = {}
    for p in _code_files():
        text = p.read_text(encoding="utf-8")
        for pat in _GATE_PATTERNS:
            for fid in re.findall(pat, text):
                if fid not in known:
                    unknown.setdefault(fid, set()).add(p.relative_to(_APP).as_posix())
    assert not unknown, f"feature ids not in editions.py: {unknown}"


def test_no_elastic_product_id_left():
    hits = [p.relative_to(_APP).as_posix() for p in _code_files()
            if "rst_elastic_ai_copilot" in p.read_text(encoding="utf-8")]
    assert hits == []


def test_product_id_is_the_single_source():
    from backend import content_store, release_store
    assert content_store.APP_ID == product.PRODUCT_ID
    assert release_store.APP_ID == product.PRODUCT_ID
    assert product.DEFAULT_PRODUCT_ID == "rst_prometheus_ai_copilot"


def test_license_status_reports_the_enterprise_features():
    from backend.main import app
    body = TestClient(app).get("/api/license/status").json()
    assert set(body["entitled"]) == set(editions.ENTERPRISE_FEATURES)
    assert "community_quota" not in body


def test_enterprise_routes_answer_403_without_a_license(monkeypatch):
    from backend.main import app
    monkeypatch.setattr(license_state, "premium_entitled", lambda feature: False)
    c = TestClient(app)
    r = c.get("/api/network/capacity")
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "feature_needs_enterprise"
    assert r.json()["params"]["feature"] == editions.CAPACITY_FORECAST
    r = c.post("/api/report/incident", json={"alert": {"alertname": "x"}})
    assert r.status_code == 403 and r.json()["code"] == "incident_report_needs_enterprise"


# Where the license is decided; None in the open source tree.
_LICENSING = feature_unlock.load_ee("licensing")
_REAL_PREMIUM_ENTITLED = _LICENSING and _LICENSING.premium_entitled
_REAL_IS_LICENSED = _LICENSING and _LICENSING.is_licensed


@pytest.fixture(params=["unactivated", "invalid", "expired", "revoked", "heartbeat_lost"])
def open_source(request, monkeypatch):
    """No usable license — every way that can happen, with the real checks. A dead
    license still carries its features, so ["*"] must not count."""
    if _LICENSING is None:
        return
    monkeypatch.setattr(_LICENSING, "premium_entitled", _REAL_PREMIUM_ENTITLED)
    monkeypatch.setattr(_LICENSING, "is_licensed", _REAL_IS_LICENSED)
    monkeypatch.setattr(_LICENSING, "get_state", lambda: {"status": request.param})
    monkeypatch.setattr(_LICENSING, "_state", {"payload": {"features": ["*"]}})


def test_no_usable_license_is_the_open_source_edition(open_source):
    assert license_state.edition() == "community"
    assert not any(license_state.premium_entitled(f) for f in editions.ENTERPRISE_FEATURES)


def test_free_routes_work_without_a_usable_license(open_source, monkeypatch):
    """The free features answer whatever the license looks like: an invalid one
    falls back to the open source edition instead of locking the product."""
    from backend import aicore_routes, alert_rules_routes, feature_unlock, main, platform_ops_routes, triage_routes

    async def triage(*a, **k):
        return {"clusters": []}

    async def investigate(*a, **k):
        return {"alert_type": "T", "summary": "basic"}

    async def agentic(*a, **k):
        raise AssertionError("multi-round investigation ran without a license")

    async def rule(*a, **k):
        return {"rule_type": "alert"}

    async def run_all():
        return {"verdict": "ok", "counts": {}, "checks": []}

    async def generate(*a, **k):
        return {"period": "daily", "markdown": "# r", "degraded": []}

    monkeypatch.setattr(triage_routes, "triage_alerts", triage)
    monkeypatch.setattr(aicore_routes, "investigate_alert", investigate)
    ee = feature_unlock.load_ee("agentic_investigate")
    if ee is not None:
        monkeypatch.setattr(ee, "agentic_enabled", lambda: True)
        monkeypatch.setattr(ee, "agentic_investigate_alert", agentic)
    monkeypatch.setattr(alert_rules_routes, "generate_detection_rule", rule)
    monkeypatch.setattr(platform_ops_routes.checks, "run_all", run_all)
    monkeypatch.setattr(main.gw_reports, "generate", generate)

    c = TestClient(main.app)
    alert = {"alert": {"alertname": "x"}}
    assert c.post("/api/triage/batch", json={}).status_code == 200
    r = c.post("/api/investigate-alert", json=alert)
    assert r.status_code == 200 and r.json()["summary"] == "basic"
    r = c.post("/api/investigate-alert/stream", json=alert)
    assert r.status_code == 200 and "basic" in r.text
    assert c.post("/api/detection-rule/generate", json={"question": "link down"}).status_code == 200
    assert c.get("/api/platform/checkup").status_code == 200
    assert c.get("/api/reports/history").status_code != 403
    assert c.post("/api/reports/generate", json={"period": "daily"}).status_code == 200
    assert c.get("/api/network/noise").status_code != 403


def test_every_engine_loads_without_a_usable_license(open_source):
    from backend import feature_unlock, prompts
    for engine in feature_unlock._ENGINES:
        assert feature_unlock.load_premium(engine)
    assert prompts.platform_interpret_system_prompt() and prompts.detection_rule_system_prompt()


def test_without_ee_the_product_is_the_open_source_edition(monkeypatch):
    """The open source build ships no backend/ee: even a valid license unlocks nothing,
    and nothing crashes on the missing modules."""
    from backend.main import app
    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    assert feature_unlock.load_ee("agentic_investigate") is None
    assert license_state.edition() == "community"
    c = TestClient(app)
    status = c.get("/api/license/status").json()
    assert status["status"] == "unactivated" and status["can_activate"] is False
    assert not any(status["entitled"].values())
    assert c.get("/api/network/capacity").status_code == 403
    assert c.post("/api/report/incident", json={"investigation": {"a": 1}}).status_code == 403


def test_the_core_never_imports_ee_directly():
    """Only feature_unlock.load_ee may reach backend.ee; anything else would break
    the open source build."""
    pat = re.compile(r"^\s*(?:from|import)\s+(?:backend)?\.*ee(?:\.|\s)", re.M)
    hits = [p.relative_to(_BACKEND).as_posix() for p in _BACKEND.rglob("*.py")
            if "ee" not in p.relative_to(_BACKEND).parts and "tests" not in p.parts
            and pat.search(p.read_text(encoding="utf-8"))]
    assert hits == []
