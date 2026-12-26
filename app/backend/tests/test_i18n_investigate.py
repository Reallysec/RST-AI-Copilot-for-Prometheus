# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Investigation progress and fixed fallback text follow the UI language (see output_lang)."""
import asyncio
import contextvars

from backend import output_lang
from backend.investigate import _degraded_result, emit_stage


def _run(lang, fn):
    def go():
        output_lang.set_for_request(lang)
        return fn()
    return contextvars.Context().run(go)


def _stage(key, label):
    seen = []

    async def sink(evt):
        seen.append(evt)

    asyncio.run(emit_stage(sink, key, label, "active"))
    return seen[0]["label"]


def test_stage_label_follows_language():
    assert _run("en", lambda: _stage("retrieve", "检索证据")) == "Gathering evidence"
    assert _run("en", lambda: _stage("context", "拉取实时指标")) == "Fetching live metrics"
    assert _run("zh", lambda: _stage("retrieve", "检索证据")) == "检索证据"
    # Unknown key: the label is passed through as is.
    assert _run("en", lambda: _stage("other", "其它")) == "其它"


def test_degraded_summary_follows_language():
    assert _run("en", lambda: _degraded_result()["summary"]).startswith("The model's output could not be parsed")
    assert _run("zh", lambda: _degraded_result()["summary"]).startswith("模型本次输出无法解析")
