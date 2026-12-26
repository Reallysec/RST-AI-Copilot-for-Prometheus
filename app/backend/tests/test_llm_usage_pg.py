# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Token usage accounting behind the AI settings cost card."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend import llm_usage


@pytest.mark.asyncio
async def test_usage_upserts_per_day_provider_model(pg):
    u = SimpleNamespace(prompt_tokens=100, completion_tokens=20)
    await llm_usage.record("ark", "doubao", u)
    await llm_usage.record("ark", "doubao", {"prompt_tokens": 5, "completion_tokens": 1})
    await llm_usage.record("backup", "qwen", None)  # provider sent no usage: still a call
    s = await llm_usage.summary(7)
    by = {r["provider"]: r for r in s["by_model"]}
    assert (by["ark"]["calls"], by["ark"]["prompt_tokens"], by["ark"]["completion_tokens"]) == (2, 105, 21)
    assert (by["backup"]["calls"], by["backup"]["prompt_tokens"]) == (1, 0)
    assert len(s["by_day"]) == 1 and s["by_day"][0]["calls"] == 3


@pytest.mark.asyncio
async def test_no_database_is_empty():
    await llm_usage.record("ark", "m", None)
    assert (await llm_usage.summary())["by_model"] == []
