# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""轮次生命周期：open(pending) → settle(done/failed/aborted)，reap 收 pending 超时 +
删空壳，给模型的历史只含成功轮次。内存后端；PostgreSQL 后端见 test_core_stores_pg.py。"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import conversation as conv  # noqa: E402


@pytest.fixture(autouse=True)
def _mem(monkeypatch):
    monkeypatch.delenv("RST_CONVERSATION_BACKEND", raising=False)
    conv._store.clear()
    yield
    conv._store.clear()


def _run(coro):
    return asyncio.run(coro)


# ── 内存后端 ────────────────────────────────────────────────────────────────

def test_open_creates_conversation_with_first_turn_pending():
    cid, tid = _run(conv.open_turn(None, {"question": "q1", "index": "idx"}))
    entry = _run(conv.get(cid))
    assert entry and len(entry["turns"]) == 1
    t = entry["turns"][0]
    assert t["turn_id"] == tid and t["status"] == "pending" and t["question"] == "q1"


def test_settle_done_fills_promql_and_keeps_order():
    cid, tid = _run(conv.open_turn(None, {"question": "q1", "index": "idx"}))
    _run(conv.settle_turn(cid, tid, conv.TURN_DONE, {"promql": {"expr": "up"}, "explanation": "ok"}))
    cid2, tid2 = _run(conv.open_turn(cid, {"question": "q2", "index": "idx"}))
    assert cid2 == cid
    turns = _run(conv.get(cid))["turns"]
    assert [t["status"] for t in turns] == ["done", "pending"]
    assert turns[0]["promql"] == {"expr": "up"}


def test_failed_and_aborted_turns_stay_in_history_but_not_in_prompt():
    cid, t1 = _run(conv.open_turn(None, {"question": "q1", "index": "idx"}))
    _run(conv.settle_turn(cid, t1, conv.TURN_FAILED, {"error": {"code": "x", "message": "boom"}}))
    _, t2 = _run(conv.open_turn(cid, {"question": "q2", "index": "idx"}))
    _run(conv.settle_turn(cid, t2, conv.TURN_ABORTED))
    _, t3 = _run(conv.open_turn(cid, {"question": "q3", "index": "idx"}))
    _run(conv.settle_turn(cid, t3, conv.TURN_DONE, {"promql": {"expr": "up == 0"}}))
    turns = _run(conv.get(cid))["turns"]
    assert [t["status"] for t in turns] == ["failed", "aborted", "done"]
    assert turns[0]["error"]["message"] == "boom"
    # 失败 / 中断的不喂给模型
    assert [t["question"] for t in conv.turns_for_prompt(turns)] == ["q3"]


def test_remember_executed_query_replaces_the_generated_expression():
    cid, tid = _run(conv.open_turn(None, {"question": "show the up metric"}))
    _run(conv.settle_turn(cid, tid, conv.TURN_DONE, {
        "promql": {"expr": 'up{job="snmp"} == 0', "type": "instant"},
        "explanation": "label matchers select no series",
    }))
    changed = _run(conv.remember_executed_query(
        cid, tid, {"expr": "up", "type": "instant"}, owner=None))
    assert changed is True
    turn = _run(conv.get(cid))["turns"][0]
    assert turn["promql"]["expr"] == "up"
    assert turn["explanation"] == ""
    assert turn["status"] == "done"
    # Re-running the same query does not rewrite the turn.
    assert _run(conv.remember_executed_query(cid, tid, {"expr": "up", "type": "instant"})) is False


def test_remember_executed_query_ignores_a_foreign_owner_and_a_pending_turn():
    cid, tid = _run(conv.open_turn(None, {"question": "q"}, owner="alice"))
    _run(conv.settle_turn(cid, tid, conv.TURN_DONE, {"promql": {"expr": "up", "type": "instant"}}, owner="alice"))
    assert _run(conv.remember_executed_query(cid, tid, {"expr": "up == 0", "type": "instant"}, owner="bob")) is False
    assert _run(conv.get(cid, owner="alice"))["turns"][0]["promql"]["expr"] == "up"
    cid2, tid2 = _run(conv.open_turn(None, {"question": "still pending"}))
    assert _run(conv.remember_executed_query(cid2, tid2, {"expr": "up", "type": "instant"})) is False


def test_remember_executed_query_rescues_a_turn_whose_generated_query_was_rejected():
    cid, tid = _run(conv.open_turn(None, {"question": "inbound bandwidth"}))
    _run(conv.settle_turn(cid, tid, conv.TURN_FAILED, {
        "error": {"code": "promql_invalid", "message": "parse error"}}))
    assert _run(conv.remember_executed_query(
        cid, tid, {"expr": "rate(ifHCInOctets[5m])", "type": "instant"})) is True
    turn = _run(conv.get(cid))["turns"][0]
    assert turn["status"] == "done"
    assert turn["promql"]["expr"] == "rate(ifHCInOctets[5m])"
    assert not turn.get("error")
    assert [t["question"] for t in conv.turns_for_prompt([turn])] == ["inbound bandwidth"]
    # An aborted turn stays as it was.
    cid2, tid2 = _run(conv.open_turn(None, {"question": "stopped"}))
    _run(conv.settle_turn(cid2, tid2, conv.TURN_ABORTED))
    assert _run(conv.remember_executed_query(cid2, tid2, {"expr": "up", "type": "instant"})) is False


def test_settle_bad_status_rejected():
    cid, tid = _run(conv.open_turn(None, {"question": "q", "index": "i"}))
    with pytest.raises(ValueError):
        _run(conv.settle_turn(cid, tid, "weird"))


def test_open_ignores_foreign_conversation_and_starts_fresh():
    cid, _ = _run(conv.open_turn(None, {"question": "q", "index": "i"}, owner="alice"))
    cid2, _ = _run(conv.open_turn(cid, {"question": "q2", "index": "i"}, owner="bob"))
    assert cid2 != cid
    assert len(_run(conv.get(cid, owner="alice"))["turns"]) == 1


def test_summary_carries_last_status_and_no_empty_conversations():
    cid, tid = _run(conv.open_turn(None, {"question": "q", "index": "i"}))
    _run(conv.settle_turn(cid, tid, conv.TURN_FAILED, {"error": {"code": "x", "message": "m"}}))
    lst = _run(conv.list_all())
    assert lst["total"] == 1
    assert lst["conversations"][0]["turn_count"] == 1
    assert lst["conversations"][0]["last_status"] == "failed"


def test_reap_times_out_old_pending_and_deletes_empties():
    cid, tid = _run(conv.open_turn(None, {"question": "q", "index": "i"}))
    # 手工把它做旧 + 塞一个老版本留下的空壳
    conv._store[cid]["turns"][0]["timestamp"] = time.time() - conv.PENDING_STALE_S - 1
    conv._store["empty"] = {"id": "empty", "owner": None, "turns": [], "last_at": time.time(), "created_at": time.time()}
    fresh_cid, _ = _run(conv.open_turn(None, {"question": "fresh", "index": "i"}))
    out = _run(conv.reap_stale())
    assert out == {"timed_out": 1, "empties": 1}
    assert "empty" not in conv._store
    assert conv._store[cid]["turns"][0]["status"] == "failed"
    assert conv._store[cid]["turns"][0]["error"]["code"] == "turn_reaped"
    assert conv._store[fresh_cid]["turns"][0]["status"] == "pending"  # 新的不动


def test_legacy_turns_without_status_count_as_done():
    # 老记录（append_turn 时代）没有 status 字段，历史照旧喂给模型。
    assert conv.turns_for_prompt([{"question": "q", "promql": {"a": 1}}]) == [{"question": "q", "promql": {"a": 1}}]


def test_legacy_dsl_key_reads_as_promql():
    # Turns stored before the rename keep their query under `dsl`.
    assert conv.turns_for_prompt([{"question": "q", "dsl": {"expr": "up"}}]) ==         [{"question": "q", "promql": {"expr": "up"}}]
    cid, tid = _run(conv.open_turn(None, {"question": "q1"}))
    _run(conv.settle_turn(cid, tid, conv.TURN_DONE, {"dsl": {"expr": "up"}}))
    t = _run(conv.get(cid))["turns"][0]
    assert t["promql"] == {"expr": "up"} and "dsl" not in t


# PostgreSQL backend: see test_core_stores_pg.py::test_conversation_pg_*.
