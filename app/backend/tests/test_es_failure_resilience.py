# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""数据库短暂读不到的时候，不许把已有的投递配置覆盖掉。

`except Exception` 兜太宽的老毛病：把超时当成「文档不存在」，返回默认值，于是保存
动作写出去的是一次全量覆盖 —— 已配的投递目标、SMTP 凭据、订阅周期一起没了。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import db  # noqa: E402
from backend.notify import config as notify_config  # noqa: E402


class _Boom(Exception):
    """就是读不到。"""


@pytest.fixture
def broken_db(monkeypatch):
    written: list = []

    async def arow(*a, **kw):
        raise _Boom("connection timed out")

    async def arowcount(*a, **kw):
        written.append(a)
        return 1

    monkeypatch.setenv("RST_DB_URL", "postgresql://unused/x")
    monkeypatch.setattr(db, "arow", arow)
    monkeypatch.setattr(db, "arowcount", arowcount)
    return written


@pytest.mark.asyncio
async def test_a_read_failure_never_overwrites_the_notify_config(broken_db):
    with pytest.raises(_Boom):
        await notify_config.save_smtp({"host": "mail.example.com", "port": 587, "from_addr": "a@b.c"})
    assert broken_db == [], "读失败之后不该写出任何东西"


@pytest.mark.asyncio
async def test_a_read_failure_still_lets_the_page_render(broken_db):
    """纯读退回默认值 —— 少显示几行，不毁数据。"""
    cfg = await notify_config.get_config(redact=True)
    assert cfg["targets"] == []
