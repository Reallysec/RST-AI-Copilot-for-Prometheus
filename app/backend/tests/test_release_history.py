# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Release notes, update history and the "updated from X to Y" notice."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import license_state as ls  # noqa: E402
from backend import release_history as rh  # noqa: E402
from backend import release_notes as rn  # noqa: E402
from backend import release_store  # noqa: E402

NOTES = "# Notes\n\nintro\n\n---\n\n" + "\n---\n\n".join(
    f"## {v} — {d}\n\n### New\n- en {v}\n\n<!-- zh -->\n\n### 新增\n- zh {v}\n"
    for v, d in (("1.4.0", "2027-01-03"), ("1.3.1", "2027-01-02"), ("1.3.0", "2027-01-01"),
                 ("1.2.31", "2026-12-24"), ("1.2.30", "2026-12-22")))
T0 = 1_800_000_000


@pytest.fixture
def env(tmp_path, monkeypatch):
    public, state, rel = tmp_path / "public", tmp_path / "state", tmp_path / "release"
    for d in (public / "history", state, rel):
        d.mkdir(parents=True)
    notes = tmp_path / "RELEASE-NOTES.md"
    notes.write_text(NOTES, encoding="utf-8")
    monkeypatch.setenv("RST_UPDATER_STATUS_DIR", str(public))
    monkeypatch.setenv("RST_SETTINGS_FILE", str(state / "settings.yml"))
    monkeypatch.setenv("RST_RELEASE_DIR", str(rel))
    monkeypatch.setenv("RST_RELEASE_NOTES_FILE", str(notes))
    monkeypatch.setattr(ls, "_available_release", None)
    monkeypatch.setattr(release_store, "APP_VERSION", "1.4.0")
    return public


def _rec(public: Path, at: int, frm: str, to: str, state="succeeded", action="install", **kw):
    rid = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(at))}-1"
    data = {"action": action, "state": state, "version_from": frm, "version_to": to,
            "version_now": to if state == "succeeded" else frm, "started_at": rh._iso(at),
            "finished_at": rh._iso(at + 60), "requested_by": "alice", "method": "online", **kw}
    (public / "history" / f"{rid}.json").write_text(json.dumps(data), encoding="utf-8")
    return rid


def _versions(notes):
    return [n["version"] for n in notes]


# ── notes ────────────────────────────────────────────────────────────────────

def test_parse_and_between_compare_versions_as_numbers():
    notes = rn.parse(NOTES.replace("\n", "\r\n") + "\n---\n\n## 1.10.0 — unreleased\n\ntext\n")
    assert _versions(notes)[0] == "1.10.0" and notes[0]["published_at"] == ""
    assert notes[1] == {"version": "1.4.0", "published_at": "2027-01-03T00:00:00Z",
                        "notes_en": "### New\n- en 1.4.0", "notes_zh": "### 新增\n- zh 1.4.0"}
    assert _versions(rn.between(notes, "1.2.31", "1.4.0")) == ["1.4.0", "1.3.1", "1.3.0"]


def test_manifest_notes_of_the_wrong_shape_are_dropped():
    assert rn.clean(None) == [] and rn.clean({"a": 1}) == []
    out = rn.clean([{"version": "1.0"}, {"version": "../x"}, "x", {"version": "1.1", "notes_en": 5, "kind": "bundle"}])
    assert out == [{"version": "1.1", "published_at": "", "notes_zh": "", "notes_en": ""},
                   {"version": "1.0", "published_at": "", "notes_zh": "", "notes_en": ""}]


def test_the_repository_notes_use_the_fixed_section_names():
    """Versions after 0.2.9 only; what is already published stays as it was."""
    allowed = {"en": ["Before you upgrade", "New", "Improvements", "Fixes", "Security", "Upgrade notes"],
               "zh": ["升级前请注意", "新增", "改进", "修复", "安全", "升级说明"]}
    path = _APP.parent / "docs" / "RELEASE-NOTES.md"
    for n in rn.read(path):
        if rn.ver_key(n["version"]) <= (0, 2, 9):
            continue
        for lang, names in allowed.items():
            used = [ln[4:].strip() for ln in n[f"notes_{lang}"].splitlines() if ln.startswith("### ")]
            assert used == [x for x in names if x in used] and used, (n["version"], lang, used)


# ── history ──────────────────────────────────────────────────────────────────

def test_fresh_install_has_no_history_and_no_notice(env):
    rh.note_start()
    o = rh.overview()
    assert o["history"] == [] and o["pending"] is None and rh.notice() is None
    assert _versions(o["recent"]) == ["1.4.0", "1.3.1", "1.3.0"]


def test_three_newest_updates_with_the_skipped_versions(env):
    for i, (a, b) in enumerate((("1.2.29", "1.2.30"), ("1.2.30", "1.2.31"), ("1.2.31", "1.3.0"), ("1.3.0", "1.4.0"))):
        _rec(env, T0 + i * 1000, a, b)
    o = rh.overview()
    assert [r["version_to"] for r in o["history"]] == ["1.4.0", "1.3.0", "1.2.31"]
    assert _versions(o["history"][0]["notes"]) == ["1.4.0", "1.3.1"] and o["recent"] == []
    assert o["history"][0]["operator"] == "alice" and o["history"][0]["method"] == "online"


def test_failed_update_to_an_unknown_version_uses_the_kept_notes(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    (env.parent / "RELEASE-NOTES.md").write_text(NOTES[NOTES.index("## 1.3.0"):], encoding="utf-8")
    rid = _rec(env, T0, "1.3.0", "1.4.0", state="rolled_back", message="health check failed — see log")
    (env / "history" / f"{rid}.md").write_text(NOTES, encoding="utf-8")
    r = rh.overview()["history"][0]
    assert r["state"] == "rolled_back" and r["version_now"] == "1.3.0"
    assert _versions(r["notes"]) == ["1.4.0", "1.3.1"]
    assert r["message"].startswith("health check failed")
    assert rh.notice() is None


def test_going_back_marks_the_update_as_rolled_back(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    _rec(env, T0, "1.3.0", "1.4.0")
    _rec(env, T0 + 1000, "1.4.0", "1.3.0", action="rollback", requested_by="bob")
    h = rh.overview()["history"]
    assert len(h) == 1 and h[0]["state"] == "rolled_back" and h[0]["version_now"] == "1.3.0"
    assert h[0]["version_to"] == "1.4.0" and h[0]["rolled_back_by"] == "bob"
    assert rh.notice() is None


def test_version_change_without_a_host_record_is_noticed_at_startup(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.2.31")
    rh.note_start(T0)
    monkeypatch.setattr(release_store, "APP_VERSION", "1.4.0")
    rh.note_start(T0 + 500)
    rh.note_start(T0 + 900)          # a plain restart adds nothing
    h = rh.overview()["history"]
    assert [(r["version_from"], r["version_to"], r["method"], r["operator"]) for r in h] == [("1.2.31", "1.4.0", "cli", "")]
    assert _versions(rh.notice()["notes"]) == ["1.4.0", "1.3.1", "1.3.0"]


def test_the_host_record_replaces_what_the_gateway_saw(env, monkeypatch):
    """The new gateway starts (and sees the change) before the host writes its record;
    a rolled-back update makes it start twice."""
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    rh.note_start(T0)
    monkeypatch.setattr(release_store, "APP_VERSION", "1.4.0")
    rh.note_start(T0 + 1020)
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    rh.note_start(T0 + 1050)
    assert len(rh.records()) == 2
    _rec(env, T0 + 1000, "1.3.0", "1.4.0", state="rolled_back")
    assert [r["state"] for r in rh.records()] == ["rolled_back"]


def test_damaged_and_odd_records_are_skipped(env):
    (env / "history" / "20270101T000000Z-1.json").write_text("{", encoding="utf-8")
    (env / "history" / "20270101T000001Z-1.json").write_text("[]", encoding="utf-8")
    (env / "history" / "20270101T000002Z-1.json").write_text('{"state":"succeeded","version_to":"$(id)"}', encoding="utf-8")
    (env / "history" / "bad name.json").write_text("{}", encoding="utf-8")
    assert rh.records() == []


# ── notice ───────────────────────────────────────────────────────────────────

def test_dismissing_hides_the_notice_until_the_next_update(env):
    _rec(env, T0, "1.2.31", "1.4.0")
    n = rh.notice()
    assert (n["version_from"], n["version_to"]) == ("1.2.31", "1.4.0")
    assert _versions(n["notes"]) == ["1.4.0", "1.3.1", "1.3.0"]
    rh.dismiss(T0 + 30)              # the host's record may be finished after the click
    assert rh.notice() is None
    rh.note_start(T0 + 40)           # keeps the dismissal
    assert rh.notice() is None
    _rec(env, T0 + 5000, "1.3.1", "1.4.0")
    assert rh.notice()["version_from"] == "1.3.1"


def test_a_rollback_finds_its_update_past_failed_attempts_and_other_rollbacks(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.2.31")
    _rec(env, T0, "1.2.31", "1.3.0")
    _rec(env, T0 + 1000, "1.3.0", "1.4.0")
    _rec(env, T0 + 2000, "1.4.0", "1.5.0", state="failed")
    _rec(env, T0 + 3000, "1.4.0", "1.3.0", action="rollback")
    _rec(env, T0 + 4000, "1.3.0", "1.2.31", action="rollback")
    assert [(r["version_from"], r["version_to"], r["state"], r["version_now"]) for r in rh.records()] == [
        ("1.2.31", "1.3.0", "rolled_back", "1.2.31"),
        ("1.3.0", "1.4.0", "rolled_back", "1.3.0"),
        ("1.4.0", "1.5.0", "failed", "1.4.0")]


def test_a_failed_attempt_does_not_use_up_an_unread_notice(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    _rec(env, T0, "1.2.31", "1.3.0")
    _rec(env, T0 + 1000, "1.3.0", "1.4.0", state="rolled_back")
    _rec(env, T0 + 2000, "1.3.0", "1.4.0", state="failed")
    assert rh.notice()["version_to"] == "1.3.0"
    # Updated and then gone back by hand: still the update to what runs now.
    _rec(env, T0 + 3000, "1.3.0", "1.4.0")
    _rec(env, T0 + 4000, "1.4.0", "1.3.0", action="rollback")
    assert (rh.notice()["version_from"], rh.notice()["version_to"]) == ("1.2.31", "1.3.0")
    # Gone back past the update itself: nothing left to announce.
    monkeypatch.setattr(release_store, "APP_VERSION", "1.2.31")
    _rec(env, T0 + 5000, "1.3.0", "1.2.31", action="rollback")
    assert rh.notice() is None


def test_a_failed_switch_does_not_hide_the_notice_of_what_still_runs(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    _rec(env, T0, "1.2.31", "1.3.0")
    # `compose up` failed after the tag was switched
    _rec(env, T0 + 1000, "1.3.0", "1.4.0", state="failed", version_now="1.4.0")
    assert rh.notice()["version_to"] == "1.3.0"
    monkeypatch.setattr(release_store, "APP_VERSION", "1.4.0")
    assert rh.notice() is None


def test_a_later_failed_update_does_not_hide_the_notice(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.1")
    _rec(env, T0, "1.2.31", "1.3.1")
    _rec(env, T0 + 1000, "1.3.1", "1.4.0", state="rolled_back")
    assert (rh.notice()["version_from"], rh.notice()["version_to"]) == ("1.2.31", "1.3.1")
    rh.dismiss(T0 + 2000)
    assert rh.notice() is None


# ── before the update ────────────────────────────────────────────────────────

def _staged(env, version):
    manifest = {"release_version": version, "release_notes": rn.parse(NOTES)}
    (env.parent / "release" / "current.json").write_text(
        json.dumps({"staged_version": version, "manifest": manifest}), encoding="utf-8")


def test_pending_lists_every_version_in_between(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.2.31")
    monkeypatch.setattr(ls, "_available_release", {"version": "1.4.0", "release_notes": rn.parse(NOTES)})
    p = rh.overview()["pending"]
    assert (p["version_from"], p["version_to"]) == ("1.2.31", "1.4.0")
    assert _versions(p["notes"]) == ["1.4.0", "1.3.1", "1.3.0"]
    _staged(env, "1.3.0")            # an older staged release does not hide the newer offer
    assert rh.overview()["pending"]["version_to"] == "1.4.0"
    monkeypatch.setattr(ls, "_available_release", None)   # offline after the download
    assert _versions(rh.overview()["pending"]["notes"]) == ["1.3.0"]


def test_pending_without_notes_still_names_the_version(env, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.2.31")
    monkeypatch.setattr(ls, "_available_release", {"version": "1.4.0", "release_notes": None})
    assert rh.overview()["pending"] == {"version_from": "1.2.31", "version_to": "1.4.0", "notes": []}


# ── endpoints ────────────────────────────────────────────────────────────────

def test_endpoints(env, monkeypatch):
    from fastapi.testclient import TestClient
    from backend import main
    monkeypatch.setattr(main, "require_admin", lambda request: None)
    _rec(env, T0, "1.3.1", "1.4.0")
    monkeypatch.setattr(ls, "_available_release", {"version": "1.5.0", "release_notes": rn.parse(NOTES)})
    c = TestClient(main.app)
    assert "release_notes" not in c.get("/api/admin/release/status").json()["available"]
    assert c.get("/api/admin/release/notes").json()["history"][0]["version_to"] == "1.4.0"
    assert c.get("/api/admin/release/notice").json()["notice"]["version_to"] == "1.4.0"
    assert c.post("/api/admin/release/notice/dismiss").status_code == 200
    assert c.get("/api/admin/release/notice").json() == {"notice": None}


def test_endpoints_are_for_administrators(env, monkeypatch):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from backend import main

    def deny(request):
        raise HTTPException(403)
    monkeypatch.setattr(main, "require_admin", deny)
    c = TestClient(main.app)
    assert [c.get("/api/admin/release/notes").status_code, c.get("/api/admin/release/notice").status_code,
            c.post("/api/admin/release/notice/dismiss").status_code] == [403, 403, 403]
