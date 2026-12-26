# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Conversation state for multi-turn DSL generation.

Two interchangeable backends behind one async interface:

  * memory (no database) — bounded LRU dict, max 200 conversations, 1h idle TTL.
    Zero-config, but state is lost on restart and not shared across workers.

  * pg — one row per conversation in PostgreSQL (`rst_conversations`,
    migration core/003). Survives restarts, shared across workers. Used
    whenever the database is configured, unless `RST_CONVERSATION_BACKEND=memory`.
    TTL: `RST_CONVERSATION_TTL_DAYS` (default 7). Database errors degrade
    gracefully — "no multi-turn memory for this request", never a failed query.

Callers use the module-level functions and never see which backend is active.

轮次的生命周期（2026-09-15 起）：
    open_turn   问题发出去的那一刻就落一条 status=pending 的轮次；会话不存在时，
                会话和这第一轮**同一次写入**——结构上不再有「有壳没轮次」的空会话。
    settle_turn 流结束改 done（补 dsl / explanation），出错改 failed（存 error），
                客户端断开改 aborted。失败也是历史：用户问过、答失败了，这一问
                要留着，能重试。
    reap_stale  网关中途挂掉会留下永远 pending 的轮次；启动时 + 定期把超过
                PENDING_STALE_S 的 pending 改成 failed(timeout)，顺手删掉老版本
                留下的 0 轮次空壳。
"""

import asyncio
import logging
import os
import time
import uuid
from collections import OrderedDict
from typing import Any

from . import db, user_db
from .api_errors import MESSAGES

logger = logging.getLogger("rst.conversation")

MAX_CONVERSATIONS = 200
TURN_RETAIN = 4
TTL_SECONDS = 3600  # in-memory idle TTL

TURN_PENDING = "pending"
TURN_DONE = "done"
TURN_FAILED = "failed"
TURN_ABORTED = "aborted"
TURN_STATUSES = (TURN_PENDING, TURN_DONE, TURN_FAILED, TURN_ABORTED)
# pending 超过这么久没人来 settle，就当网关当时挂了。生成本身有 45s 首字上限 +
# 180s 供应商超时，10 分钟够宽。
PENDING_STALE_S = 600


def new_id() -> str:
    return uuid.uuid4().hex


# 归属判定在 `user_db` 里 —— 这两个存储各写过一份一模一样的，而那一份要知道
# 「这个部署配没配用户表」才能决定空 owner 放不放行。
_owner_matches = user_db.owner_matches


# ─────────────────────────────── backend selection ───────────────────────────────


def _use_es() -> bool:
    """True → the PostgreSQL backend (see module docstring)."""
    if os.environ.get("RST_CONVERSATION_BACKEND", "").strip().lower() == "memory":
        return False
    return db.enabled()


TABLE = "rst_conversations"


def _es_ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_CONVERSATION_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 7 * 86400


# ─────────────────────────────── public async API ───────────────────────────────


async def get(conv_id: str, owner: str | None = None) -> dict[str, Any] | None:
    entry = await _es_get(conv_id) if _use_es() else await _mem_get(conv_id)
    if entry is None:
        return None
    if not _owner_matches(entry.get("owner"), owner):
        return None
    entry["turns"] = [compat_turn(t) for t in entry.get("turns") or []]
    return entry


def compat_turn(t: dict[str, Any]) -> dict[str, Any]:
    """Turns stored before the rename carry the query under `dsl`; read it as `promql`."""
    if "dsl" in t and "promql" not in t:
        t = {k: v for k, v in t.items() if k != "dsl"} | {"promql": t["dsl"]}
    return t


def _new_pending(turn: dict[str, Any]) -> dict[str, Any]:
    return {"turn_id": new_id(), "timestamp": time.time(), "status": TURN_PENDING, **turn}


async def open_turn(
    conv_id: str | None, turn: dict[str, Any], owner: str | None = None
) -> tuple[str, str]:
    """问题发出去：落一条 pending 轮次。会话不存在（或不是自己的）就连会话一起建。
    返回 (conv_id, turn_id)。"""
    record = _new_pending(turn)
    if _use_es():
        cid = await _es_open_turn(conv_id, record, owner)
    else:
        cid = await _mem_open_turn(conv_id, record, owner)
    return cid, record["turn_id"]


def _same_query(stored: Any, query: dict[str, Any]) -> bool:
    if not isinstance(stored, dict):
        return False
    keys = ("expr", "type", "start", "end", "step")
    def norm(q: dict[str, Any], key: str) -> str:
        if key == "type":
            return str(q.get("type") or "instant")
        return str(q.get(key) or "")
    return all(norm(stored, k) == norm(query, k) for k in keys)


async def remember_executed_query(
    conv_id: str, turn_id: str, query: dict[str, Any], owner: str | None = None,
) -> bool:
    """Store the PromQL that actually ran, when the operator replaced the generated one.

    Generation settles the turn with the query it wrote. A later edit runs
    through /api/execute and used to leave the conversation holding the
    discarded expression, so reopening the thread showed a query that did not
    produce the chart. Returns whether the stored turn changed. A missing or
    foreign conversation is a no-op: saving history must not fail the query.

    A failed turn counts too: a query Prometheus rejected still opens the
    editor, and once the operator's fix runs, the turn is done with that query.
    Pending (still generating) and aborted turns are left alone.
    """
    if not conv_id or not turn_id or not isinstance(query, dict) or not query.get("expr"):
        return False
    entry = await get(conv_id, owner)
    if not entry:
        return False
    turn = next((t for t in entry.get("turns") or [] if t.get("turn_id") == turn_id), None)
    if not turn or turn.get("status") not in (TURN_DONE, TURN_FAILED):
        return False
    stored = turn.get("promql")
    if turn.get("status") == TURN_DONE and _same_query(stored, query):
        return False
    fields: dict[str, Any] = {"promql": query}
    if turn.get("status") == TURN_FAILED:
        fields["error"] = None
    # The saved explanation describes the generated expression. Once the
    # expression changes, that sentence would contradict the query on screen.
    if not isinstance(stored, dict) or stored.get("expr") != query.get("expr"):
        fields["explanation"] = ""
    await settle_turn(conv_id, turn_id, TURN_DONE, fields, owner)
    return True


async def settle_turn(
    conv_id: str, turn_id: str, status: str, fields: dict[str, Any] | None = None,
    owner: str | None = None,
) -> None:
    """把一条 pending 轮次收尾：done / failed / aborted，附带 promql / error 等字段。
    找不到轮次（会话过期、被删、ES 抖了）就算了——收尾失败不该让请求失败。"""
    if status not in TURN_STATUSES:
        raise ValueError(f"bad turn status {status!r}")
    patch = {**(fields or {}), "status": status, "settled_at": time.time()}
    if _use_es():
        await _es_settle_turn(conv_id, turn_id, patch, owner)
        return
    await _mem_settle_turn(conv_id, turn_id, patch, owner)


def turns_for_prompt(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给模型看的历史：只要成功且有 DSL 的轮次。失败 / 中断的问题没有可延续的
    查询，喂进去只会让模型把上一轮的错误当上下文。"""
    return [t for t in map(compat_turn, turns)
            if t.get("status", TURN_DONE) == TURN_DONE and t.get("promql")]


async def reap_stale() -> dict[str, int]:
    """pending 超时 → failed(timeout)；0 轮次的空壳 → 删。返回 {"timed_out", "empties"}。"""
    if _use_es():
        return await _es_reap_stale()
    return await _mem_reap_stale()


def _stale_patch() -> dict[str, Any]:
    return {
        "status": TURN_FAILED,
        "settled_at": time.time(),
        "error": {"code": "turn_reaped", "message": MESSAGES["turn_reaped"]},
    }


async def delete(conv_id: str, owner: str | None = None) -> bool:
    # Owner-scoped delete: only the owner may remove their conversation.
    if owner is not None and await get(conv_id, owner) is None:
        return False
    if _use_es():
        return await _es_delete(conv_id)
    return await _mem_delete(conv_id)


async def list_all(limit: int = 30, offset: int = 0, owner: str | None = None) -> dict[str, Any]:
    if _use_es():
        return await _es_list_all(limit, offset, owner)
    return await _mem_list_all(limit, offset, owner)


# ─────────────────────────────── in-memory backend ───────────────────────────────

_store: OrderedDict[str, dict[str, Any]] = OrderedDict()
_lock = asyncio.Lock()


async def _mem_get(conv_id: str) -> dict[str, Any] | None:
    async with _lock:
        entry = _store.get(conv_id)
        if not entry:
            return None
        if time.time() - entry["last_at"] > TTL_SECONDS:
            del _store[conv_id]
            return None
        _store.move_to_end(conv_id)
        return _copy(entry)


async def _mem_open_turn(conv_id: str | None, record: dict[str, Any], owner: str | None) -> str:
    async with _lock:
        entry = _store.get(conv_id) if conv_id else None
        if entry and (time.time() - entry["last_at"] > TTL_SECONDS or not _owner_matches(entry.get("owner"), owner)):
            entry = None
        if entry is None:
            cid = new_id()
            now = time.time()
            entry = {"id": cid, "owner": owner, "turns": [], "last_at": now, "created_at": now}
            _store[cid] = entry
        entry["turns"].append(record)
        entry["turns"] = entry["turns"][-TURN_RETAIN:]
        entry["last_at"] = time.time()
        _store.move_to_end(entry["id"])
        _evict_locked()
        return entry["id"]


async def _mem_settle_turn(conv_id: str, turn_id: str, patch: dict[str, Any], owner: str | None) -> None:
    async with _lock:
        entry = _store.get(conv_id)
        if not entry or not _owner_matches(entry.get("owner"), owner):
            return
        for t in entry["turns"]:
            if t.get("turn_id") == turn_id:
                t.update(patch)
                entry["last_at"] = time.time()
                return


async def _mem_reap_stale() -> dict[str, int]:
    timed_out = empties = 0
    cutoff = time.time() - PENDING_STALE_S
    async with _lock:
        for cid in list(_store):
            entry = _store[cid]
            if not entry["turns"]:
                del _store[cid]
                empties += 1
                continue
            for t in entry["turns"]:
                if t.get("status") == TURN_PENDING and float(t.get("timestamp") or 0) < cutoff:
                    t.update(_stale_patch())
                    timed_out += 1
    return {"timed_out": timed_out, "empties": empties}


async def _mem_delete(conv_id: str) -> bool:
    async with _lock:
        return _store.pop(conv_id, None) is not None


async def _mem_list_all(limit: int, offset: int, owner: str | None = None) -> dict[str, Any]:
    """Return summaries of all live conversations, newest first."""
    async with _lock:
        # 先按 TTL 清一遍：`_mem_get` 读到过期项会当场删掉并返回 None，列表却
        # 一直把它们列出来——用户在切换器里点开 1 小时前的会话就是 404。列表和
        # 单条读必须是同一个「还活着」的定义。
        _evict_locked()
        # Newest first — _store is LRU, so iterate reversed.
        items = [e for e in reversed(_store.values()) if _owner_matches(e.get("owner"), owner)]
        total = len(items)
        page = items[offset : offset + limit]
        summaries = [_summary(e) for e in page]
        return {"total": total, "conversations": summaries}


def _evict_locked() -> None:
    while len(_store) > MAX_CONVERSATIONS:
        _store.popitem(last=False)
    now = time.time()
    expired = [k for k, v in _store.items() if now - v["last_at"] > TTL_SECONDS]
    for k in expired:
        _store.pop(k, None)


def _copy(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "owner": entry.get("owner"),
        "turns": [dict(t) for t in entry["turns"]],
        "last_at": entry["last_at"],
        "created_at": entry["created_at"],
    }


def _summary(e: dict[str, Any]) -> dict[str, Any]:
    turns = e.get("turns") or []
    return {
        "id": e["id"],
        "created_at": e["created_at"],
        "last_at": e["last_at"],
        "turn_count": len(turns),
        "first_question": (turns[0]["question"] if turns else None),
        # 列表上给个状态点：最后一轮失败 / 中断 / 还在跑。老记录没有 status，按 done。
        "last_status": (turns[-1].get("status", TURN_DONE) if turns else None),
    }


# ─────────────────────────────── postgres backend ───────────────────────────────
#
# One row per conversation: {id, owner, turns jsonb, created_at, last_at}. Reads
# filter out rows older than the TTL; list calls purge them at most hourly.
# Function names keep upstream's `_es_` prefix so the public API above reads
# the same; "es" here means "the durable store".


def _es_expired(entry: dict[str, Any]) -> bool:
    last_at = entry.get("last_at") or 0
    return (time.time() - float(last_at)) > _es_ttl_seconds()


def _row_entry(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "owner": row["owner"],
        "turns": list(row["turns"] or []),
        "last_at": row["last_at"],
        "created_at": row["created_at"],
    }


async def _es_get(conv_id: str) -> dict[str, Any] | None:
    try:
        row = await db.arow(
            f"SELECT id, owner, turns, created_at, last_at FROM {TABLE} WHERE id = %s", (conv_id,))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation get failed ({conv_id}): {e}")
        return None
    if row is None or _es_expired(row):
        return None
    return _row_entry(row)


def _mutate_blocking(conv_id: str, owner: str | None, mutate) -> bool:
    # Row lock instead of upstream's seq_no retry loop: a concurrent settle on
    # another worker waits for this one instead of overwriting its turn.
    with db.transaction() as conn:
        row = conn.execute(
            f"SELECT owner, turns, last_at FROM {TABLE} WHERE id = %s FOR UPDATE", (conv_id,)
        ).fetchone()
        if row is None:
            return False
        r_owner, turns, last_at = row
        if not _owner_matches(r_owner, owner) or _es_expired({"last_at": last_at}):
            return False
        turns = mutate(list(turns or []))
        if turns is None:
            return False
        conn.execute(
            f"UPDATE {TABLE} SET turns = %s, last_at = %s WHERE id = %s",
            (db.Json(turns[-TURN_RETAIN:]), time.time(), conv_id),
        )
        return True


async def _es_mutate_turns(conv_id: str, owner: str | None, mutate, what: str) -> bool:
    """读-改-写一条会话的 turns。`mutate(turns) -> turns | None`（None = 没什么可改）。
    返回是否写成功；会话不存在 / 不是自己的 / 数据库抖了都返回 False（只记 warning）。"""
    try:
        return await asyncio.to_thread(_mutate_blocking, conv_id, owner, mutate)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation {what} failed ({conv_id}): {e}")
        return False


async def _es_open_turn(conv_id: str | None, record: dict[str, Any], owner: str | None) -> str:
    if conv_id and await _es_mutate_turns(conv_id, owner, lambda ts: ts + [record], "open"):
        return conv_id
    # 没有可续的会话：会话 + 第一轮一次写入。
    cid = new_id()
    now = time.time()
    try:
        await db.arun(
            f"INSERT INTO {TABLE} (id, owner, turns, created_at, last_at) VALUES (%s, %s, %s, %s, %s)",
            (cid, owner, db.Json([record]), now, now),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation create failed ({cid}): {e}")
    return cid


async def _es_settle_turn(conv_id: str, turn_id: str, patch: dict[str, Any], owner: str | None) -> None:
    def _apply(turns: list[dict[str, Any]]):
        hit = False
        for t in turns:
            if t.get("turn_id") == turn_id:
                t.update(patch)
                hit = True
        return turns if hit else None

    await _es_mutate_turns(conv_id, owner, _apply, "settle")


_PENDING_FILTER = '[{"status": "pending"}]'


def _reap_blocking() -> dict[str, int]:
    out = {"timed_out": 0, "empties": 0}
    cutoff = time.time() - PENDING_STALE_S
    with db.transaction() as conn:
        out["empties"] = conn.execute(
            f"DELETE FROM {TABLE} WHERE jsonb_array_length(turns) = 0").rowcount
        rows = conn.execute(
            f"SELECT id, turns FROM {TABLE} WHERE last_at >= %s AND turns @> %s::jsonb FOR UPDATE",
            (time.time() - _es_ttl_seconds(), _PENDING_FILTER),
        ).fetchall()
        for cid, turns in rows:
            changed = 0
            for t in turns:
                if t.get("status") == TURN_PENDING and float(t.get("timestamp") or 0) < cutoff:
                    t.update(_stale_patch())
                    changed += 1
            if changed:
                conn.execute(f"UPDATE {TABLE} SET turns = %s WHERE id = %s", (db.Json(turns), cid))
                out["timed_out"] += changed
    return out


async def _es_reap_stale() -> dict[str, int]:
    """pending 超时的轮次改 failed；0 轮次的空壳删掉。"""
    try:
        out = await asyncio.to_thread(_reap_blocking)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation reap failed: {e}")
        return {"timed_out": 0, "empties": 0}
    if out["timed_out"] or out["empties"]:
        logger.info("conversation reap", extra=out)
    return out


async def _es_delete(conv_id: str) -> bool:
    try:
        return await db.arowcount(f"DELETE FROM {TABLE} WHERE id = %s", (conv_id,)) > 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation delete failed ({conv_id}): {e}")
        return False


# 过期行的清理节流：不另起调度器，列表请求顺手带一次，一小时最多一次。
_PURGE_INTERVAL_S = 3600
_last_purge_at = 0.0


async def _es_purge_expired(cutoff: float) -> int:
    global _last_purge_at
    now = time.time()
    if now - _last_purge_at < _PURGE_INTERVAL_S:
        return 0
    _last_purge_at = now
    await _es_reap_stale()
    try:
        deleted = await db.arowcount(f"DELETE FROM {TABLE} WHERE last_at < %s", (cutoff,))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation purge failed: {e}")
        return 0
    if deleted:
        logger.info(f"conversation purge: {deleted} expired")
    return deleted


def _reset_purge_for_tests() -> None:
    global _last_purge_at
    _last_purge_at = 0.0


async def _es_list_all(limit: int, offset: int, owner: str | None = None) -> dict[str, Any]:
    cutoff = time.time() - _es_ttl_seconds()
    await _es_purge_expired(cutoff)
    where, params = "last_at >= %s", [cutoff]
    if owner is not None:
        where += " AND owner = %s"
        params.append(owner)
    try:
        total = (await db.arun(f"SELECT count(*) FROM {TABLE} WHERE {where}", tuple(params),
                               fetch=True))[0][0]
        rows = await db.arows(
            f"SELECT id, owner, turns, created_at, last_at FROM {TABLE} WHERE {where}"
            " ORDER BY last_at DESC LIMIT %s OFFSET %s",
            (*params, limit, offset),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation list failed: {e}")
        return {"total": 0, "conversations": []}
    return {"total": total, "conversations": [_summary(_row_entry(r)) for r in rows]}
