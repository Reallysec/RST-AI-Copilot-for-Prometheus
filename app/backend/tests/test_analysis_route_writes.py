# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Route writes are best-effort: a record() failure must not break the endpoint."""
import os
import sys
from pathlib import Path

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

# Demo mode (open) + no license BEFORE importing the app (mirrors test_api_state.py).
os.environ.pop("RST_GATEWAY_SHARED_SECRET", None)
os.environ.pop("RST_ADMIN_TOKEN", None)

from backend import aicore_routes, analysis_store, main  # noqa: E402


def test_record_failure_does_not_break_investigate(monkeypatch):
    from fastapi.testclient import TestClient

    canned_result = {"alert_type": "T", "severity": "warning", "summary": "s"}

    async def fake_investigate_alert(*a, **k):
        return canned_result

    async def boom(*a, **k):
        raise RuntimeError("record down")

    monkeypatch.setattr(aicore_routes.feature_unlock, "entitled", lambda *a, **k: False)
    monkeypatch.setattr(aicore_routes, "investigate_alert", fake_investigate_alert)
    monkeypatch.setattr(analysis_store, "record", boom)

    with TestClient(main.app) as client:
        r = client.post("/api/investigate-alert", json={"alert": {"alertname": "x"}})

    # A record() failure must not break or alter the endpoint response.
    assert r.status_code == 200
    assert r.json() == canned_result


def test_endpoints_reference_analysis_store():
    # Guard: both endpoints wire the archive write.
    ai_src = Path(aicore_routes.__file__).read_text(encoding="utf-8")
    triage_src = (Path(main.__file__).parent / "triage_routes.py").read_text(encoding="utf-8")
    assert 'analysis_store.record("investigation"' in ai_src
    assert 'analysis_store.record("triage"' in triage_src
