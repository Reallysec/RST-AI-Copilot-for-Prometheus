# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Second i18n sweep: backend-generated text the English UI used to show in Chinese."""
import asyncio
import contextvars

import pytest

from backend import embeddings, explain, output_lang
from backend.notify import dingtalk, email, wecom
from backend.notify.errors import ChannelError


def _in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        out = fn()
        return asyncio.run(out) if asyncio.iscoroutine(out) else out
    return contextvars.Context().run(run)


def _raises(lang, fn, exc=Exception):
    def call():
        with pytest.raises(exc) as ei:
            out = fn()
            if asyncio.iscoroutine(out):
                asyncio.run(out)
        return str(ei.value)
    return _in(lang, call)


def test_embedding_model_required():
    assert _raises("en", lambda: embeddings.probe_embedding("", "", "")) == "model is required"
    assert _raises("zh", lambda: embeddings.probe_embedding("", "", "")) == "model 必填"


def test_explain_fallback(monkeypatch):
    async def no_rag(prompt, top_k=3, retrieval_query=None, masker=None):
        return prompt, []

    def broken_router():
        raise RuntimeError("down")

    monkeypatch.setattr(explain, "augment_prompt_sources", no_rag)
    monkeypatch.setattr(explain, "get_router", broken_router)
    series = {"metric": {"__name__": "up", "instance": "core-01"}, "value": [0, "1"]}
    en = _in("en", lambda: explain.explain_series(series))
    zh = _in("zh", lambda: explain.explain_series(series))
    assert en["degraded"] and en["summary"].startswith("The model output could not be parsed")
    assert zh["summary"].startswith("模型本次输出无法解析")


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class _Client:
    def __init__(self, resp):
        self._resp = resp

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, *a, **kw):
        return self._resp


@pytest.mark.parametrize("module,url,en_prefix,zh_prefix", [
    (dingtalk, "https://oapi.dingtalk.com/robot/send?access_token=x", "DingTalk errcode=300005",
     "钉钉 errcode=300005"),
    (wecom, "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x", "WeCom errcode=300005",
     "企业微信 errcode=300005"),
])
def test_delivery_errors(monkeypatch, module, url, en_prefix, zh_prefix):
    resp = _Resp({"errcode": 300005, "errmsg": "token is not exist"})
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda *a, **kw: _Client(resp))
    assert _raises("en", lambda: module.send(url, {}), ChannelError).startswith(en_prefix)
    assert _raises("zh", lambda: module.send(url, {}), ChannelError).startswith(zh_prefix)


def test_email_no_recipients():
    assert _raises("en", lambda: email.send([], {}), ChannelError) == "No recipients"
    assert _raises("zh", lambda: email.send([], {}), ChannelError) == "没有收件人"
