# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Generic webhook channel: POST the neutral event as JSON to any http(s) URL
(a ticketing system, an internal bot, a custom relay).

Body: ``{"source": <product id>, "kind", "heading", "subject",
"severity", "fields": [{"label", "value"}], "body_md", "link"}``.

With a secret set, the request carries ``X-RST-Signature: sha256=<hex>`` —
HMAC-SHA256 of the raw body — so the receiver can check it came from us.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
from typing import Any
from urllib.parse import urlparse

import httpx

from .. import output_lang
from ..api_errors import ApiError
from .errors import ChannelError
from .payload import Payload
from ..product import PRODUCT_ID

_TIMEOUT_SECONDS = 10.0
#: Instance-metadata endpoints: an outbound POST there is never a receiver.
_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "100.100.100.200"}


class WebhookError(ChannelError):
    pass


def validate_webhook_url(url: str) -> None:
    """http(s) only; no loopback / link-local / metadata literal hosts.
    ponytail: literal-host check only, a DNS name resolving into blocked space
    passes — the URL is admin-configured; add resolution if that changes."""
    raw = (url or "").strip()
    if not raw:
        raise ApiError("webhook_url_required")
    u = urlparse(raw)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ApiError("webhook_url_invalid", value=repr(raw[:80]))
    host = u.hostname.lower()
    if host in _BLOCKED_HOSTS:
        raise ApiError("webhook_host_refused", host=repr(host))
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if ip.is_loopback or ip.is_link_local:
        raise ApiError("webhook_host_refused", host=repr(host))


def render(payload: Payload) -> dict[str, Any]:
    return {
        "source": PRODUCT_ID,
        "kind": payload.kind,
        "heading": payload.heading,
        "subject": payload.subject,
        "severity": payload.severity,
        "fields": [{"label": k, "value": v} for k, v in payload.fields],
        "body_md": payload.body_md,
        "link": payload.link,
    }


def sign(secret: str, raw: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


async def send(webhook_url: str, body: dict[str, Any], *, secret: str | None = None,
               verify_tls: bool = True) -> None:
    validate_webhook_url(webhook_url)
    raw = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-RST-Signature"] = sign(secret, raw)
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, verify=verify_tls) as client:
            resp = await client.post(webhook_url, content=raw, headers=headers)
    except httpx.HTTPError as e:
        raise WebhookError(output_lang.t(f"Webhook 请求失败：{e or type(e).__name__}", f"Webhook request failed: {e or type(e).__name__}"),
                           retryable=True) from e
    if resp.status_code >= 300:
        raise WebhookError(output_lang.t(f"Webhook HTTP {resp.status_code}", f"Webhook HTTP {resp.status_code}"),
                           retryable=resp.status_code >= 500 or resp.status_code == 429)
