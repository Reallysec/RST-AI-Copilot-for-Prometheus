# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""db.py migrations + the four core stores on a real PostgreSQL.

Replaces the ES-backed store tests (analysis_store*, audit_summary,
conversation_es_purge / index_mapping). Needs RST_TEST_PG_URL — see the `pg`
fixture in conftest; without it every test here is skipped, which is not green.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend import analysis_store, audit, conversation as conv, db, user_db, user_state


# ───────────────────────────── migrations ─────────────────────────────


def test_migration_files_sorted_by_domain_then_number(tmp_path: Path):
    for rel in ("rules/001_a.sql", "core/002_b.sql", "core/001_a.sql", "core/notes.txt", "aicore/001_kb.sql"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("SELECT 1;")
    # core/ (extensions) first even though "aicore" sorts before it.
    assert [k for k, _ in db.migration_files(tmp_path)] == [
        "core/001_a.sql", "core/002_b.sql", "aicore/001_kb.sql", "rules/001_a.sql"]


def test_migrate_is_idempotent_and_enables_vector(pg, tmp_path):
    assert pg.migrate() == []  # fixture already applied everything
    (tmp_path / "zz").mkdir()
    (tmp_path / "zz" / "001_t.sql").write_text("CREATE TABLE zz_t (v vector(3));")
    assert pg.migrate(tmp_path) == ["zz/001_t.sql"]
    assert pg.migrate(tmp_path) == []
    pg.run("INSERT INTO zz_t VALUES ('[1,2,3]')")


def test_failed_migration_rolls_back_and_is_retried(pg, tmp_path):
    (tmp_path / "zz").mkdir()
    f = tmp_path / "zz" / "001_bad.sql"
    f.write_text("CREATE TABLE zz_half (a int); SELECT no_such_fn();")
    with pytest.raises(Exception):
        pg.migrate(tmp_path)
    assert pg.run("SELECT to_regclass('zz_half')", fetch=True)[0][0] is None
    f.write_text("CREATE TABLE zz_half (a int);")
    assert pg.migrate(tmp_path) == ["zz/001_bad.sql"]


def test_legacy_analyst_role_reads_as_operator(pg):
    pg.run("INSERT INTO rst_users (username, password_hash, role) VALUES ('old', 'x', 'analyst')")
    user_db.invalidate()
    assert user_db.role_of("old") == "operator"


# ───────────────────────────── audit ─────────────────────────────


@pytest.mark.asyncio
async def test_audit_write_and_query_with_summary(pg, monkeypatch):
    monkeypatch.setattr(audit, "_get_sinks", lambda: [])
    await audit.write_event("generate", user={"username": "alice"}, duration_ms=100)
    await audit.write_event("generate", user={"username": "bob"}, duration_ms=300)
    await audit.write_event("silence_create", user={"username": "alice"}, outcome="error",
                            index="core-sw-01")
    out = await audit.query_events()
    assert out["total"] == 3 and out["audit_enabled"] is True
    assert out["events"][0]["action"] == "silence_create"  # newest first
    s = out["summary"]
    assert {"key": "generate", "count": 2} in s["by_action"]
    assert s["duration_p50_ms"] == 200
    # Every hourly bucket of the 24h window is present, failures counted.
    assert len(s["over_time"]) >= 24
    assert sum(b["failed"] for b in s["over_time"]) == 1

    only = await audit.query_events(user="alice", target="core-sw-01")
    assert only["total"] == 1
    page = await audit.query_events(size=1, offset=1)
    assert page["total"] == 3 and len(page["events"]) == 1


@pytest.mark.asyncio
async def test_audit_percentiles_stay_null_without_timings(pg, monkeypatch):
    monkeypatch.setattr(audit, "_get_sinks", lambda: [])
    await audit.write_event("login")
    s = (await audit.query_events())["summary"]
    assert s["duration_p50_ms"] is None and s["duration_p95_ms"] is None


@pytest.mark.asyncio
async def test_audit_window_excludes_old_events(pg, monkeypatch):
    monkeypatch.setattr(audit, "_get_sinks", lambda: [])
    await audit.write_event("generate")
    later = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    assert (await audit.query_events(from_ts=later))["total"] == 0


@pytest.mark.asyncio
async def test_audit_forward_failure_marked_on_row(pg, monkeypatch):
    class _Fail:
        kind = "webhook"

        async def write(self, event):
            return False

    monkeypatch.setattr(audit, "_get_sinks", lambda: [_Fail()])
    await audit.write_event("execute")
    doc = (await audit.query_events())["events"][0]
    assert doc["forward_failed"] == ["webhook"]


# ───────────────────────────── user_state ─────────────────────────────


@pytest.mark.asyncio
async def test_user_state_upsert_list_delete(pg):
    await user_state.put("alice", "pref", "ui", {"cols": [1]}, "alice")
    await user_state.put("alice", "pref", "ui", {"cols": [2]}, "alice")
    assert await user_state.get("alice", "pref", "ui") == {"cols": [2]}
    await user_state.put("alice", "pref", "other", "x", "alice")
    items = await user_state.list_items("alice", "pref")
    assert [i["key"] for i in items] == ["other", "ui"]  # newest first
    assert await user_state.get("bob", "pref", "ui") is None
    assert await user_state.delete("alice", "pref", "ui") is True
    assert await user_state.delete("alice", "pref", "ui") is False


@pytest.mark.asyncio
async def test_first_admin_inherits_legacy_shared_bucket(pg, monkeypatch):
    monkeypatch.setattr(user_db, "first_admin", lambda: "root")
    await user_state.put("_shared", "saved_query", "q1", {"v": 1}, None)
    assert await user_state.get("root", "saved_query", "q1") == {"v": 1}
    assert await user_state.get("alice", "saved_query", "q1") is None
    await user_state.put("root", "saved_query", "q1", {"v": 2}, "root")
    assert [i["value"] for i in await user_state.list_items("root", "saved_query")] == [{"v": 2}]
    assert await user_state.delete("root", "saved_query", "q1") is True
    assert await user_state.list_items("root", "saved_query") == []


@pytest.mark.asyncio
async def test_user_state_without_db_says_so(monkeypatch):
    from backend.api_errors import ApiError

    with pytest.raises(ApiError) as e:
        await user_state.get("a", "pref", "ui")
    assert e.value.code == "db_not_configured"


# ───────────────────────────── analysis_store ─────────────────────────────


@pytest.mark.asyncio
async def test_analysis_record_derives_and_reads_back(pg):
    doc = {"alert_type": "接口 down", "summary": "核心交换机上行口 down", "severity": "high",
           "affected_assets": [{"type": "device", "id": "core-sw-01"}], "degraded": False}
    rid = await analysis_store.record("investigation", doc, owner="alice")
    got = await analysis_store.get_record(rid, owner="alice")
    assert got["title"] == "接口 down" and got["severity"] == "high"
    assert got["subject"] == {"type": "device", "value": "core-sw-01"}
    assert got["payload"] == doc and isinstance(got["created_at"], float)
    assert await analysis_store.get_record(rid, owner="bob") is None


@pytest.mark.asyncio
async def test_analysis_triage_takes_max_severity(pg):
    doc = {"total_clusters": 2, "clusters": [
        {"severity": "low", "recommendation": "观察"}, {"severity": "critical"}]}
    rid = await analysis_store.record("triage", doc)
    rec = await analysis_store.get_record(rid)
    assert rec["severity"] == "critical" and rec["subject"]["type"] == "triage"


@pytest.mark.asyncio
async def test_analysis_list_filters(pg):
    a = await analysis_store.record("investigation", {"alert_type": "链路抖动", "summary": "Gi0/1"}, owner="alice")
    await analysis_store.record("triage", {"clusters": []}, owner="alice")
    await analysis_store.record("investigation", {"alert_type": "CPU 高"}, owner="bob")
    r = await analysis_store.list_records(None, 50, None, "alice")
    assert r["total"] == 2
    assert (await analysis_store.list_records("triage", 50, None, None))["total"] == 1
    hit = await analysis_store.list_records(None, 50, None, None, q="链路 gi0/1")
    assert [x["id"] for x in hit["records"]] == [a]
    assert (await analysis_store.list_records(None, 50, None, None, q="100%"))["total"] == 0
    assert (await analysis_store.list_records(None, 1, None, None))["total"] == 3
    assert (await analysis_store.list_records(None, 50, time.time() - 3600, None))["total"] == 0


@pytest.mark.asyncio
async def test_analysis_ttl_is_a_hard_floor(pg):
    rid = await analysis_store.record("triage", {"clusters": []})
    pg.run("UPDATE rst_analysis SET created_at = created_at - 400 * 86400 WHERE id = %s", (rid,))
    assert (await analysis_store.list_records(None, 50, None, None, since=0))["total"] == 0
    assert await analysis_store.get_record(rid) is None


@pytest.mark.asyncio
async def test_analysis_without_db_is_not_recorded():
    assert await analysis_store.record("triage", {"clusters": []}) is None
    assert await analysis_store.list_records(None, 10, None, None) == {"total": 0, "records": []}


# ───────────────────────────── conversation (pg backend) ─────────────────────────────


@pytest.mark.asyncio
async def test_conversation_pg_lifecycle(pg):
    assert conv._use_es()
    cid, tid = await conv.open_turn(None, {"question": "q0"}, owner="alice")
    await conv.settle_turn(cid, tid, conv.TURN_DONE, {"promql": {"expr": "up"}}, owner="alice")
    for n in range(1, conv.TURN_RETAIN + 2):
        await conv.open_turn(cid, {"question": f"q{n}"}, owner="alice")
    entry = await conv.get(cid, owner="alice")
    assert len(entry["turns"]) == conv.TURN_RETAIN
    assert await conv.get(cid, owner="bob") is None
    # someone else's id → a new conversation, not an append
    cid2, _ = await conv.open_turn(cid, {"question": "x"}, owner="bob")
    assert cid2 != cid
    lst = await conv.list_all(owner="alice")
    assert lst["total"] == 1 and lst["conversations"][0]["turn_count"] == conv.TURN_RETAIN
    assert await conv.delete(cid, owner="bob") is False
    assert await conv.delete(cid, owner="alice") is True


@pytest.mark.asyncio
async def test_conversation_pg_reap_and_purge(pg):
    cid, tid = await conv.open_turn(None, {"question": "q"})
    old = time.time() - conv.PENDING_STALE_S - 5
    pg.run("UPDATE rst_conversations SET turns = jsonb_set(turns, '{0,timestamp}', to_jsonb(%s::float))",
           (old,))
    pg.run("INSERT INTO rst_conversations (id, created_at, last_at) VALUES ('empty', 0, %s)",
           (time.time(),))
    out = await conv.reap_stale()
    assert out == {"timed_out": 1, "empties": 1}
    t = (await conv.get(cid))["turns"][0]
    assert t["status"] == conv.TURN_FAILED and t["error"]["code"] == "turn_reaped"

    pg.run("UPDATE rst_conversations SET last_at = 0")
    conv._reset_purge_for_tests()
    assert (await conv.list_all())["total"] == 0
    assert pg.run("SELECT count(*) FROM rst_conversations", fetch=True)[0][0] == 0


@pytest.mark.asyncio
async def test_conversation_memory_backend_can_be_forced(pg, monkeypatch):
    monkeypatch.setenv("RST_CONVERSATION_BACKEND", "memory")
    assert not conv._use_es()


@pytest.mark.asyncio
async def test_failed_means_every_outcome_but_success(pg):
    """Rows up to 0.3.0 say fail / failure / error for the same thing."""
    for outcome in ("success", "error", "fail", "failure"):
        await audit.write_event("generate", outcome=outcome)
    out = await audit.query_events(outcome="failed")
    assert out["total"] == 3 and {e["outcome"] for e in out["events"]} == {"error", "fail", "failure"}
    assert (await audit.query_events(outcome="error"))["total"] == 1  # any other value is exact
    s = (await audit.query_events())["summary"]["over_time"]
    assert sum(b["count"] for b in s) == 4 and sum(b["failed"] for b in s) == 3
