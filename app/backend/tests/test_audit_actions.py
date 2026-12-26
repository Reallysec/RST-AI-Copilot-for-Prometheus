# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit action names: defined once (audit_actions), labelled on the audit page."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend import audit, audit_actions

_APP = Path(__file__).resolve().parents[2]


def _backend_literals() -> set[str]:
    found: set[str] = set()
    for p in (_APP / "backend").rglob("*.py"):
        if "tests" in p.parts or "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        found |= set(re.findall(r"""write_event\(\s*["']([^"']+)["']""", text))
        # module-local helpers that pass the action through (network/routes.py `_audit`)
        found |= set(re.findall(r"""_audit\(\s*request,\s*["']([^"']+)["']""", text))
    return found


def test_every_written_action_is_registered():
    assert _backend_literals() - audit_actions.ALL == set()


def test_every_registered_action_has_a_page_label():
    src = (_APP / "frontend" / "src" / "locales" / "audit.ts").read_text(encoding="utf-8")
    body = src[src.index("export const ACTION_KEY"):]
    labelled = set(re.findall(r"^\s+([a-z_]+): 'act", body, re.M))
    assert audit_actions.ALL - labelled == set()
    assert labelled - audit_actions.ALL == set()


def test_user_management_is_audited(monkeypatch):
    from backend import main, user_db

    seen: list[tuple[str, str | None]] = []

    async def fake_write(action, **kw):
        seen.append((action, kw.get("index")))

    monkeypatch.setattr(audit, "write_event", fake_write)
    monkeypatch.setattr(user_db, "delete_user", lambda name: None)
    monkeypatch.setattr(main, "_users_payload_off_loop", lambda: _async({"users": []}))
    r = TestClient(main.app).delete("/api/users/bob")
    assert r.status_code == 200, r.text
    assert (audit_actions.USER_DELETE, "bob") in seen


async def _async(v):
    return v
