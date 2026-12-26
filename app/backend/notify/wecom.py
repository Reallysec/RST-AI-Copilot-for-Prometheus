# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""企业微信群机器人 webhook。

几个 IM 里最简单的一个，也正因如此有一处值得写下来：**它没有签名**，鉴权全靠
URL 里那个 key。所以这条 webhook URL 本身就是凭据 —— 泄露等于任何人都能往那个群
里发消息。它和飞书的 secret 一样按密文存（config 的 `webhook_url_enc`）。

  - 端点：qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…
  - 消息：{"msgtype":"markdown","markdown":{"content":…}}
  - 成功判据：HTTP 200 且 errcode == 0
  - markdown 支持有限：不支持表格、图片，支持 <font color="warning"> 这种内联
    着色（只有三种颜色：info 绿 / comment 灰 / warning 橙）
  - content 上限 4096 字节（UTF-8），超了整条被拒，所以在这里截断
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from .errors import ChannelError
from .payload import Payload
from .. import output_lang
from ..api_errors import ApiError
from ..product import APP_NAME

logger = logging.getLogger("rst.notify.wecom")

ALLOWED_HOSTS = ("qyapi.weixin.qq.com",)
_TIMEOUT_SECONDS = 10.0
_MAX_BYTES = 4096

# 企业微信只认这三个颜色名。
_SEVERITY_COLOR = {
    "critical": "warning",
    "warning": "warning",
    "info": "info",
}


class WecomError(ChannelError):
    pass


def validate_webhook_url(url: str) -> None:
    raw = (url or "").strip()
    if not raw:
        raise ApiError("webhook_url_required")
    u = urlparse(raw)
    if u.scheme != "https":
        raise ApiError("webhook_must_be_https", channel="企业微信")
    if u.hostname not in ALLOWED_HOSTS:
        raise ApiError("webhook_host_invalid", channel="企业微信", host=u.hostname, expected=ALLOWED_HOSTS[0])
    if "key=" not in (u.query or ""):
        raise ApiError("wecom_key_missing")


def _esc(value: Any) -> str:
    """转义 markdown 元字符 + 尖括号。尖括号尤其要转：企业微信的 markdown 认
    `<font color=...>`，不转义就等于让日志里的内容自带排版和着色。

    与钉钉同理，表里不含 `_` —— 账号名和索引名全是下划线，转了反而看不清。
    """
    s = str(value)
    for ch in "\\`*[]()":
        s = s.replace(ch, "\\" + ch)
    return s.replace("<", "&lt;").replace(">", "&gt;")


def _clip(text: str, limit: int) -> str:
    """按 UTF-8 字节数截断：不切开一个字，也不留半个转义（`\\`、`&lt`）。"""
    if len(text.encode("utf-8")) <= limit:
        return text
    cut = text.encode("utf-8")[:max(0, limit - len("…".encode("utf-8")))].decode("utf-8", "ignore")
    return re.sub(r"(?:\\|&[a-z]{0,2})$", "", cut) + "…"


def render(payload: Payload) -> dict[str, Any]:
    color = _SEVERITY_COLOR.get(payload.severity, "info")
    lines = [f'**<font color="{color}">{_esc(payload.heading)}</font>**', ""]
    colon = output_lang.t("：", ": ")
    lines += [f"> **{_esc(label)}**{colon}{_esc(value)}" for label, value in payload.fields]
    tail = ["", ""]
    if payload.link:
        tail += [f"[{output_lang.t('在产品中查看', 'View in RST')}]({payload.link})", ""]
    tail = "\n".join([*tail, APP_NAME])
    # 截正文，不截末尾的链接：正文不全时，全文就靠它。
    content = _clip("\n".join(lines), _MAX_BYTES - len(tail.encode("utf-8"))) + tail
    return {"msgtype": "markdown", "markdown": {"content": _clip(content, _MAX_BYTES)}}


async def send(
    webhook_url: str,
    body: dict[str, Any],
    *,
    secret: str | None = None,   # 企业微信不用签名；保留形参让四个渠道同形
    verify_tls: bool = True,
) -> None:
    validate_webhook_url(webhook_url)
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, verify=verify_tls) as client:
            resp = await client.post(webhook_url, json=body,
                                     headers={"Content-Type": "application/json"})
    except httpx.HTTPError as e:
        raise WecomError(output_lang.t(f"企业微信请求失败：{e}", f"WeCom request failed: {e}"),
                         retryable=True) from e

    if resp.status_code >= 500:
        raise WecomError(output_lang.t(f"企业微信 HTTP {resp.status_code}", f"WeCom HTTP {resp.status_code}"), retryable=True)
    if resp.status_code >= 400:
        raise WecomError(output_lang.t(f"企业微信 HTTP {resp.status_code}", f"WeCom HTTP {resp.status_code}"),
                         retryable=resp.status_code == 429)

    try:
        data = resp.json()
    except ValueError:
        raise WecomError(output_lang.t("企业微信返回的不是 JSON", "WeCom returned non-JSON"), retryable=True)

    code = data.get("errcode")
    if code == 0:
        return
    msg = str(data.get("errmsg") or "")
    # 45009 = 接口调用超过限制（每分钟 20 条）。其余多为 key 失效 / 参数错误。
    raise WecomError(output_lang.t(f"企业微信 errcode={code}: {msg}", f"WeCom errcode={code}: {msg}"),
                     retryable=code == 45009)
