# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""审计外发：转发失败在记录本体上留痕（外发本身的测试在 ee/test_audit_sinks.py）。

需要先说清楚这里**不**保证什么：审计事件本身不会因为转发失败而丢 —— 数据库里的审计行
才是记录本体，syslog / webhook 是额外的投递目标（见 ee/audit_sinks 模块注释）。所以
这几条测试盯的是「转发这一次」的可靠性和可观测性，不是事件的持久化。
"""
import sys
from pathlib import Path

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

import pytest  # noqa: E402

from backend import audit  # noqa: E402


# ── 记录本体上的留痕 ────────────────────────────────────────────────────

class _FailingSink:
    kind = "webhook"

    async def write(self, event):
        return False


class _OkSink:
    kind = "syslog"

    async def write(self, event):
        return True


class _Rows:
    """Stands in for the two database writes audit makes."""

    def __init__(self):
        self.marks = []

    def store(self, body):
        return 42

    def mark(self, row_id, kinds):
        self.marks.append((row_id, kinds))


def _wire_rows(monkeypatch, sinks):
    rows = _Rows()
    monkeypatch.setattr(audit, "_store", rows.store)
    monkeypatch.setattr(audit, "_store_forward_failed", rows.mark)
    monkeypatch.setattr(audit, "_enabled", lambda: True)
    monkeypatch.setattr(audit, "_get_sinks", lambda: sinks)
    return rows


@pytest.mark.anyio
async def test_failed_forward_is_marked_on_the_record(monkeypatch):
    rows = _wire_rows(monkeypatch, [_FailingSink(), _OkSink()])
    await audit.write_event("execute")
    assert rows.marks == [(42, ["webhook"])], "只该记下真的没送到的那个"


@pytest.mark.anyio
async def test_no_mark_when_every_sink_delivered(monkeypatch):
    rows = _wire_rows(monkeypatch, [_OkSink()])
    await audit.write_event("execute")
    assert rows.marks == [], "正常情况下审计的写入量不该增加"


@pytest.mark.anyio
async def test_no_mark_when_the_row_itself_was_not_written(monkeypatch):
    rows = _wire_rows(monkeypatch, [_FailingSink()])

    def boom(body):
        raise RuntimeError("db down")

    monkeypatch.setattr(audit, "_store", boom)
    await audit.write_event("execute")  # never raises
    assert rows.marks == []


@pytest.mark.anyio
async def test_a_sink_that_raises_counts_as_failed(monkeypatch):
    """契约说实现不该抛，但抛了也不能被当成送达。"""

    class _Boom:
        kind = "webhook"

        async def write(self, event):
            raise RuntimeError("boom")

    rows = _wire_rows(monkeypatch, [_Boom()])
    await audit.write_event("execute")
    assert rows.marks == [(42, ["webhook"])]
