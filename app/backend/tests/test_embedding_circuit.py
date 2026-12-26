# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""embedding 熔断：端点失败一次后冷却期内直接抛，不再每次等 SDK 重试完。"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import embeddings  # noqa: E402


class _Boom:
    calls = 0

    class embeddings:  # noqa: N801 — mimics client.embeddings.create
        @staticmethod
        async def create(**_kw):
            _Boom.calls += 1
            raise ConnectionError("Connection error.")


def test_circuit_opens_after_failure_and_recovers(monkeypatch):
    monkeypatch.setenv("RST_EMBED_COOLDOWN_S", "0.2")
    # 模型名本来从设置页配置或 env 来；开发机上有那份配置、CI 上没有，
    # 不钉住的话这条只在 CI 上红（RST_EMBED_MODEL is not set）。
    monkeypatch.setattr(embeddings, "load_embedding_config", lambda: None)
    monkeypatch.setenv("RST_EMBED_MODEL", "test-embed")
    c = embeddings.EmbeddingClient()
    c._client = _Boom()  # type: ignore[assignment]
    _Boom.calls = 0

    with pytest.raises(ConnectionError):
        asyncio.run(c.embed_texts(["q"]))
    assert _Boom.calls == 1
    # 冷却期内：不碰端点，直接 EmbeddingUnavailable。
    with pytest.raises(embeddings.EmbeddingUnavailable):
        asyncio.run(c.embed_texts(["q"]))
    assert _Boom.calls == 1
    # 冷却到期：再试一次（端点还坏 → 又熔断）。
    asyncio.run(asyncio.sleep(0.25))
    with pytest.raises(ConnectionError):
        asyncio.run(c.embed_texts(["q"]))
    assert _Boom.calls == 2
