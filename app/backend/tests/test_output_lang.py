# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The model writes user-facing text in the analyst's UI language (see output_lang)."""
import asyncio
import contextvars

from backend import output_lang
from backend.llm_router import LLMRouter, Provider

MSGS = [{"role": "system", "content": "中文输出"}, {"role": "user", "content": "q"}]


def _in_fresh_context(fn):
    return contextvars.Context().run(fn)


def test_zh_leaves_messages_untouched(monkeypatch):
    monkeypatch.delenv("RST_OUTPUT_LANG", raising=False)

    def run():
        output_lang.set_for_request("zh")
        return output_lang.with_directive(MSGS)

    assert _in_fresh_context(run) is MSGS


def test_en_appends_directive_to_system_prompt():
    def run():
        output_lang.set_for_request("en")
        return output_lang.with_directive(MSGS)

    out = _in_fresh_context(run)
    assert out[0]["content"].startswith("中文输出")
    assert out[0]["content"].endswith(output_lang.EN_DIRECTIVE)
    assert out[1] == MSGS[1]
    assert MSGS[0]["content"] == "中文输出"  # caller's list not mutated


def test_en_without_system_prompt_inserts_one():
    def run():
        output_lang.set_for_request("en-US")
        return output_lang.with_directive([{"role": "user", "content": "q"}])

    out = _in_fresh_context(run)
    assert out[0] == {"role": "system", "content": output_lang.EN_DIRECTIVE}


def test_no_request_uses_deployment_default(monkeypatch):
    monkeypatch.setenv("RST_OUTPUT_LANG", "en")
    assert _in_fresh_context(output_lang.current) == "en"
    monkeypatch.setenv("RST_OUTPUT_LANG", "fr")
    assert _in_fresh_context(output_lang.current) == "zh"


def test_unknown_cookie_falls_back_to_default(monkeypatch):
    monkeypatch.delenv("RST_OUTPUT_LANG", raising=False)

    def run():
        output_lang.set_for_request("<script>")
        return output_lang.current()

    assert _in_fresh_context(run) == "zh"


def test_router_sends_directive_to_provider(monkeypatch):
    seen = {}

    class FakeCompletions:
        async def create(self, **kw):
            seen.update(kw)
            return object()

    class FakeClient:
        chat = type("C", (), {"completions": FakeCompletions()})()

    router = LLMRouter([Provider(id="p", base_url="http://x", api_key="k", model="m")])
    monkeypatch.setattr(router, "_get_client", lambda p: FakeClient())

    async def call():
        output_lang.set_for_request("en")
        await router.chat_completion(messages=list(MSGS))

    contextvars.Context().run(asyncio.run, call())
    assert seen["messages"][0]["content"].endswith(output_lang.EN_DIRECTIVE)


def test_label_backstops_copied_chinese_schema_examples():
    """alert_type: the model sometimes copies a Chinese example
    from the paid engine's schema even under the English directive."""
    def run(lang):
        output_lang.set_for_request(lang)
        return [output_lang.label(v) for v in (
            "链路抖动", "设备不可达", "Custom label", None,
            "链路抖动 (Uplink flapping on GE1/0/1)", "接口中断（GE1/0/2）")]

    assert _in_fresh_context(lambda: run("en")) == [
        "Link flapping", "Device unreachable", "Custom label", None,
        "Uplink flapping on GE1/0/1", "GE1/0/2"]
    assert _in_fresh_context(lambda: run("zh"))[:2] == ["链路抖动", "设备不可达"]
