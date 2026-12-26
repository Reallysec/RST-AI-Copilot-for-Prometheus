# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""邮件投递：校验、渲染、以及「哪些 SMTP 错误值得重试」。

重试语义是这里最要紧的一件事。认证被拒、发件人被拒是配置错了，退避一百次还是错，
应该直接进死信让人去看；连不上、超时才值得重试。判错方向的代价是实打实的：要么
一条发不出去的信占着队列重试六轮，要么一次网络抖动把当天的报告扔进死信。
"""
import smtplib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.notify import config as cfg  # noqa: E402
from backend.notify import email as mail  # noqa: E402
from backend.notify import payload as pl  # noqa: E402


# ---- 渲染：主题行 + 不可信内容转义（render() 是发信路径的唯一渲染入口） --------


def test_alert_subject_carries_severity():
    out = mail.render(pl.from_finding({"title": "核心链路拥塞", "severity": "critical"}))
    assert out["subject"] == "[RST][CRITICAL] 核心链路拥塞"


def test_report_subject_marks_it_a_report():
    out = mail.render(pl.from_report({"period": "daily", "label": "过去 24 小时", "summary": {}}))
    assert "网络运维日报" in out["subject"] and out["subject"].startswith("[RST]")


def test_render_escapes_untrusted_html():
    """告警字段可能是攻击者写进日志的内容 —— 进 HTML 邮件正文必须转义。"""
    out = mail.render(pl.from_finding(
        {"title": "<script>alert(1)</script>", "severity": "critical"}
    ))
    assert "<script>" not in out["html"]
    assert "&lt;script&gt;" in out["html"]


# ---- 目标校验（按渠道分流） ------------------------------------------------


def test_email_target_needs_recipients():
    with pytest.raises(ValueError, match="收件人"):
        cfg._validate_target_input({"name": "运维组", "channel": "email", "recipients": []})


def test_email_target_rejects_malformed_address():
    with pytest.raises(ValueError, match="不合法"):
        cfg._validate_target_input(
            {"name": "运维组", "channel": "email", "recipients": ["not-an-address"]}
        )


def test_email_target_does_not_require_a_webhook():
    """按渠道分流的意义就在这 —— 邮件目标不该被飞书的 URL 校验拦下。"""
    cfg._validate_target_input(
        {"name": "运维组", "channel": "email", "recipients": ["soc@corp.example"]}
    )


def test_recipients_accept_a_pasted_string():
    """人是从通讯录里粘一串地址进来的，不是一个个填。"""
    assert cfg._validate_recipients("a@x.com, b@x.com;c@x.com") == [
        "a@x.com", "b@x.com", "c@x.com",
    ]


def test_recipients_dedupe():
    assert cfg._validate_recipients(["a@x.com", "a@x.com"]) == ["a@x.com"]


def test_unknown_channel_rejected():
    with pytest.raises(ValueError, match="未知渠道"):
        cfg._validate_target_input({"name": "x", "channel": "carrier-pigeon"})


# ---- SMTP 配置校验 ---------------------------------------------------------


@pytest.mark.parametrize("bad", [
    {"host": "", "port": 587, "from_addr": "a@x.com"},
    {"host": "smtp.x.com", "port": 0, "from_addr": "a@x.com"},
    {"host": "smtp.x.com", "port": 587, "from_addr": "nope"},
    {"host": "smtp.x.com", "port": 587, "from_addr": "a@x.com", "security": "rot13"},
])
def test_smtp_validation_rejects(bad):
    with pytest.raises(ValueError):
        cfg._validate_smtp(bad)


def test_smtp_validation_accepts_a_normal_config():
    cfg._validate_smtp({"host": "smtp.corp.example", "port": 465,
                        "security": "ssl", "from_addr": "copilot@corp.example"})


def test_smtp_password_never_leaves_in_the_clear():
    red = cfg._redact_smtp({"host": "smtp.x.com", "password_enc": "gAAAAA..."})
    assert "password_enc" not in red
    assert red["password_set"] is True


# ---- 重试语义 --------------------------------------------------------------


async def _send_with(monkeypatch, exc):
    monkeypatch.setattr(mail.asyncio, "to_thread",
                        lambda *a, **k: (_ for _ in ()).throw(exc))

    async def fake_smtp():
        return {"host": "smtp.x.com", "port": 587, "from_addr": "a@x.com", "password": ""}

    from backend.notify import config as c
    monkeypatch.setattr(c, "get_smtp_raw", fake_smtp)
    with pytest.raises(mail.EmailError) as ei:
        await mail.send(["b@x.com"], {"subject": "s", "text": "t"})
    return ei.value


@pytest.mark.asyncio
async def test_auth_failure_is_not_retryable(monkeypatch):
    err = await _send_with(monkeypatch, smtplib.SMTPAuthenticationError(535, b"auth failed"))
    assert err.retryable is False


@pytest.mark.asyncio
async def test_connection_error_is_retryable(monkeypatch):
    err = await _send_with(monkeypatch, OSError("connection refused"))
    assert err.retryable is True


@pytest.mark.asyncio
async def test_transient_4xx_is_retryable(monkeypatch):
    err = await _send_with(monkeypatch, smtplib.SMTPResponseException(451, b"try again later"))
    assert err.retryable is True


@pytest.mark.asyncio
async def test_mailbox_unavailable_is_not_retryable(monkeypatch):
    err = await _send_with(monkeypatch, smtplib.SMTPResponseException(550, b"relay denied"))
    assert err.retryable is False


@pytest.mark.asyncio
async def test_no_smtp_configured_fails_fast(monkeypatch):
    async def empty():
        return {}

    from backend.notify import config as c
    monkeypatch.setattr(c, "get_smtp_raw", empty)
    with pytest.raises(mail.EmailError) as ei:
        await mail.send(["b@x.com"], {"subject": "s", "text": "t"})
    assert ei.value.retryable is False


def test_footer_logo_is_embedded_not_linked(monkeypatch):
    """页脚产品标走 CID 内嵌：离网的邮件客户端拉不到外链图片。"""
    sent = []

    class FakeSMTP:
        def __init__(self, *_a, **_k): pass
        def starttls(self, **_k): pass
        def send_message(self, msg): sent.append(msg)
        def quit(self): pass

    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    body = mail.render(pl.from_finding({"title": "x", "severity": "warning"}))
    mail._send_blocking({"from_addr": "a@b.c", "host": "h", "port": 25, "security": "none"},
                        ["d@e.f"], body)
    html_part = sent[0].get_payload()[1]
    assert html_part.get_content_type() == "multipart/related"
    img = html_part.get_payload()[1]
    assert img.get_content_type() == "image/png" and img["Content-ID"] == "<rst-logo>"
    assert 'src="cid:rst-logo"' in html_part.get_payload()[0].get_content()
