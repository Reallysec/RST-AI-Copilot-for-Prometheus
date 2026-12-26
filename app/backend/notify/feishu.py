# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Feishu (Lark) custom-bot webhook provider.

Pure helpers (``sign``, ``render``, ``render_report_link_card``,
``validate_webhook_url``) + one thin async ``send``.

Feishu custom bot reference:
  - endpoint host: open.feishu.cn (CN) / open.larksuite.com (intl)
  - text:        {"msg_type":"text","content":{"text": "..."}}
  - card:        {"msg_type":"interactive","card": {...}}
  - signature (when the bot enables 签名校验):
        string_to_sign = f"{timestamp}\n{secret}"
        sign = base64( HMAC_SHA256(key=string_to_sign, msg=b"") )
    and {"timestamp": ts, "sign": sign} are merged into the POST body.
  - success is code==0 in the JSON body (HTTP is often 200 even on error).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .errors import ChannelError
from .payload import Payload
from .. import output_lang
from ..api_errors import ApiError
from ..product import APP_NAME

logger = logging.getLogger("rst.notify.feishu")

# Only these hosts may receive a webhook POST (SSRF guard — the URL is
# operator-configured but still crosses a trust boundary).
ALLOWED_HOSTS = ("open.feishu.cn", "open.larksuite.com")

_SEVERITY_TEMPLATE = {
    "critical": "red",
    "warning": "orange",
    "info": "grey",
}
_TIMEOUT_SECONDS = 8.0


class FeishuError(ChannelError):
    """Raised by ``send`` on a non-retryable or exhausted-retry failure. Carries
    ``retryable`` so the outbox can decide whether to back off or dead-letter."""

    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message, retryable=retryable)


def validate_webhook_url(url: str) -> None:
    """Raise ValueError unless ``url`` is an https Feishu/Lark bot webhook.

    Enforced at every trust boundary: config write AND send-time (defence in
    depth — a target smuggled past config validation still can't POST elsewhere).
    """
    if not url or not isinstance(url, str):
        raise ApiError("webhook_url_required")
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        raise ApiError("feishu_url_must_be_https")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ApiError(
            # 空主机用一个不带语言的记号：它会原样进 params，英文界面下不该冒出中文。
            "feishu_host_not_allowed", host=host or '—', allowed=', '.join(ALLOWED_HOSTS)
        )
    if "/open-apis/bot/v2/hook/" not in parsed.path:
        raise ApiError("feishu_path_invalid")


def sign(secret: str, timestamp: str) -> str:
    """Feishu bot signature: base64(HMAC-SHA256(key=f'{ts}\\n{secret}', msg=b'')).

    Pure + deterministic given (secret, timestamp) so it's unit-testable against
    Feishu's documented vector.
    """
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(string_to_sign.encode("utf-8"), b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


# Brand footer note on every card. Doubles as the "RST" keyword that a Feishu bot
# with 关键词 security enabled requires the message to contain.
_FOOTER = {"tag": "note", "elements": [{"tag": "plain_text", "content": APP_NAME}]}


def _card(header_title: str, template: str, elements: list[dict[str, Any]]) -> dict[str, Any]:
    """Wrap card elements into a full interactive-message body."""
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": template,
                "title": {"tag": "plain_text", "content": header_title},
            },
            "elements": [*elements, _FOOTER],
        },
    }


_LARK_MD_META = "\\`*_[]()~"


def _esc(value: Any) -> str:
    """Escape Lark-markdown metacharacters in attacker-influenced values (alert
    rule names, subjects, etc.) so crafted content can't rewrite card layout or
    inject links into the official alert channel."""
    s = str(value)
    for ch in _LARK_MD_META:
        s = s.replace(ch, "\\" + ch)
    return s


def _md(content: str) -> dict[str, Any]:
    return {"tag": "div", "text": {"tag": "lark_md", "content": content}}


def _action_button(text: str, url: str) -> dict[str, Any]:
    return {
        "tag": "action",
        "actions": [
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": text},
                "type": "primary",
                "url": url,
            }
        ],
    }


def render(payload: Payload, *, base_url: str = "") -> dict[str, Any]:
    """把中立事件渲染成飞书卡片。

    值一律转义：值里带攻击者可控内容（规则名、主体、建议）的场合，未转义的
    lark_md 元字符可以在官方告警通道里改写卡片版式、塞进一个链接。对数字和时间
    转义是无害的，所以不区分 —— 少一条「这个字段要不要转」的判断题，就少一个
    以后新增字段时忘掉的地方。
    """
    template = _SEVERITY_TEMPLATE.get(payload.severity, "blue")
    t = output_lang.t
    colon = t("：", ": ")
    lines = [f"**{_esc(label)}**{colon}{_esc(value)}" for label, value in payload.fields]
    elements: list[dict[str, Any]] = [_md("\n".join(lines))]
    if payload.link:
        elements.append(_action_button(
            t("查看完整报告", "View full report") if payload.kind == "report"
            else t("在产品中查看", "View in RST"), payload.link,
        ))
    return _card(payload.heading, template, elements)


def render_report_link_card(
    title: str, severity: str, doc_url: str | None, *, base_url: str = ""
) -> dict[str, Any]:
    """Group card for a forwarded investigation REPORT: a short header + a button
    that opens the full report. The card body is only a teaser (cards truncate
    long text), so the full report lives in the linked Feishu doc — the button is
    the point. Falls back to the in-product link when no doc was created."""
    sev = (severity or "info").lower()
    template = _SEVERITY_TEMPLATE.get(sev, "blue")
    t = output_lang.t
    lines = [
        t(f"**严重度**：{sev.upper()}", f"**Severity**: {sev.upper()}"),
        t("已生成完整调查报告。卡片仅为提要，点击下方打开全文。",
          "The full investigation report is ready. This card is a summary; open the full report below."),
    ]
    elements: list[dict[str, Any]] = [_md("\n".join(lines))]
    if doc_url:
        elements.append(_action_button(t("打开完整报告（飞书文档）", "Open full report (Feishu doc)"), doc_url))
    elif base_url:
        elements.append(_action_button(t("在产品中查看", "View in RST"), f"{base_url.rstrip('/')}/v2/analysis"))
    return _card(t(f"调查报告 · {_esc(title)}", f"Investigation report · {_esc(title)}"), template, elements)


async def send(
    webhook_url: str,
    body: dict[str, Any],
    *,
    secret: str | None = None,
    verify_tls: bool = True,
    timestamp: str | None = None,
) -> None:
    """POST a rendered card to a Feishu bot webhook. Raises ``FeishuError`` on
    failure with ``retryable`` set. Never raises anything else.

    ``timestamp`` is injectable for tests; production stamps ``int(time.time())``.
    """
    validate_webhook_url(webhook_url)  # boundary re-check
    payload = dict(body)
    if secret:
        ts = timestamp or str(int(time.time()))
        payload["timestamp"] = ts
        payload["sign"] = sign(secret, ts)

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, verify=verify_tls) as client:
            resp = await client.post(
                webhook_url, json=payload, headers={"Content-Type": "application/json"}
            )
    except httpx.HTTPError as e:
        # Network/timeout — transient, worth a retry.
        raise FeishuError(output_lang.t(f"飞书请求失败：{e}", f"Feishu request failed: {e}"),
                         retryable=True) from e

    if resp.status_code >= 500:
        raise FeishuError(output_lang.t(f"飞书 HTTP {resp.status_code}", f"Feishu HTTP {resp.status_code}"), retryable=True)
    if resp.status_code >= 400:
        # 4xx (bad URL/payload/rate) — mostly non-retryable except 429.
        raise FeishuError(
            output_lang.t(f"飞书 HTTP {resp.status_code}: {resp.text[:200]}",
                f"Feishu HTTP {resp.status_code}: {resp.text[:200]}"),
            retryable=resp.status_code == 429,
        )

    # HTTP 200 but Feishu signals logical errors in the JSON body.
    try:
        data = resp.json()
    except ValueError:
        return  # non-JSON 2xx — treat as delivered
    code = data.get("code")
    if code not in (0, None):
        # 9499 = rate limited; 19024 = sign mismatch (config error, non-retryable).
        retryable = code in (9499,)
        raise FeishuError(output_lang.t(f"飞书 code={code} msg={data.get('msg')}",
                                         f"Feishu code={code} msg={data.get('msg')}"), retryable=retryable)
