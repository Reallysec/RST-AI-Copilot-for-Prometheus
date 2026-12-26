# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notify configuration: delivery targets, SMTP, report schedule.

One JSON document in PostgreSQL (``rst_notify_config``, id='config'), written
under optimistic concurrency (``version``):

    {
      "schedule": {"periods": [...], "hour": 9, "tz": "Asia/Shanghai"},
      "targets": [ {target}, ... ],
      "smtp": {...}
    }

target = {id, channel, name, periods[], findings, finding_severity, escalations, enabled,
          created_at, updated_at,
          # webhook channels: webhook_url_enc + secret_enc
          # channel="email":  recipients[]（SMTP 服务器是全局的，见下）}

A target subscribes to reports (``periods``), AI investigation findings
(``findings``, at or above ``finding_severity``) and/or escalated triage
clusters (``escalations``, default on) — the last two are independent
switches (D32): an escalation is a person's decision, so it is not filtered by
``finding_severity``. There is deliberately no alert routing:
alerts go out through Alertmanager; this product only delivers what the AI
produced.

smtp = {host, port, security, username, password_enc, from_addr, from_name}
  —— 全局一份，不跟着目标走：客户改邮箱密码时不该改 N 个目标。

Secrets and webhook URLs (for WeCom the URL *is* the credential) are
Fernet-encrypted at rest; the redacted read used by the UI never returns them.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from .. import db
from ..api_errors import ApiError
from ..reports import PERIODS
from . import channels, secret_box

logger = logging.getLogger("rst.notify.config")

TABLE = "rst_notify_config"
_DOC_ID = "config"

SEVERITIES = ("warning", "critical")  # D4
_DEFAULT_SEVERITY = "warning"

_DEFAULT_CONFIG: dict[str, Any] = {
    "schedule": {"periods": [], "hour": 9, "tz": "Asia/Shanghai"},
    "targets": [],
    "smtp": {},
}

CHANNELS = channels.KINDS

# 邮箱地址：不做 RFC 5322 全解析，只挡住明显不是地址的输入。真正的判据是
# 「发得出去吗」，那由发信时的 SMTP 应答回答，不是这里。
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SMTP_SECURITY = ("none", "starttls", "ssl")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sev_rank(sev: str | None) -> int:
    s = (sev or "").lower()
    return SEVERITIES.index(s) if s in SEVERITIES else 0


def _default() -> dict[str, Any]:
    return {**_DEFAULT_CONFIG, "targets": [], "smtp": {}}


# ---- raw doc read/write (optimistic concurrency) -------------------------

async def _read_doc(*, strict: bool = True) -> tuple[dict[str, Any], int | None]:
    """(config, version). version None = no row yet.

    A failed read on the WRITE path raises: not knowing what is stored and then
    writing means wiping the targets and SMTP credentials. Display-only callers
    pass strict=False and get the defaults.
    """
    if not db.enabled():
        if strict:
            raise ApiError("notify_db_required", 503)
        return _default(), None
    try:
        row = await db.arow(f"SELECT doc, version FROM {TABLE} WHERE id = %s", (_DOC_ID,))
    except Exception as e:  # noqa: BLE001
        logger.warning("notify_config_read_failed", extra={"error": str(e)[:200]})
        if strict:
            raise
        return _default(), None
    if row is None:
        return _default(), None
    cfg = {**_DEFAULT_CONFIG, **(row["doc"] or {})}
    cfg.setdefault("targets", [])
    return cfg, row["version"]


async def _write_doc(cfg: dict[str, Any], version: int | None) -> None:
    if version is None:
        n = await db.arowcount(
            f"INSERT INTO {TABLE} (id, doc) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
            (_DOC_ID, db.Json(cfg)))
    else:
        n = await db.arowcount(
            f"UPDATE {TABLE} SET doc = %s, version = version + 1, updated_at = now()"
            " WHERE id = %s AND version = %s", (db.Json(cfg), _DOC_ID, version))
    if not n:
        raise ApiError("notify_config_conflict", 409)


# ---- validation ----------------------------------------------------------

def _validate_periods(periods: Any) -> list[str]:
    if not isinstance(periods, list):
        raise ApiError("periods_not_array")
    out = []
    for p in periods:
        if p not in PERIODS:
            raise ApiError("unknown_period", value=p, choices=', '.join(PERIODS))
        if p not in out:
            out.append(p)
    return out


def _validate_recipients(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [x for x in re.split(r"[,;\s]+", raw) if x]
    if not isinstance(raw, list) or not raw:
        raise ApiError("recipients_required")
    out: list[str] = []
    for addr in raw:
        addr = str(addr).strip()
        if not _EMAIL_RE.match(addr):
            raise ApiError("recipient_invalid", value=repr(addr))
        if addr not in out:
            out.append(addr)
    return out


def _validate_target_input(t: dict[str, Any], *, url_optional: bool = False) -> str:
    """Returns the normalized channel."""
    if not (t.get("name") or "").strip():
        raise ApiError("name_required")
    channel = (t.get("channel") or "").lower()
    if channel not in CHANNELS:
        raise ApiError("unknown_channel", value=channel, choices=', '.join(CHANNELS))
    if channel == "email":
        _validate_recipients(t.get("recipients"))
    elif not (url_optional and not (t.get("webhook_url") or "").strip()):
        # 编辑既有目标时留空 = 沿用已存的那条 URL（界面读不到明文）。
        channels.validate_target(channel, t)
    _validate_periods(t.get("periods", []))
    sev = (t.get("finding_severity") or _DEFAULT_SEVERITY).lower()
    if sev not in SEVERITIES:
        raise ApiError("severity_threshold_invalid", value=sev)
    return channel


def _webhook_host(url: str) -> str:
    """只留主机名。界面上要的是「这条发去哪儿」，那一段不是凭据。"""
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def _redact_target(t: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in t.items() if k not in ("secret_enc", "webhook_url_enc")}
    out["secret_set"] = bool(t.get("secret_enc"))
    url = secret_box.decrypt(str(t.get("webhook_url_enc") or ""))
    out["webhook_set"] = bool(url)
    out["webhook_host"] = _webhook_host(url)
    # 密文还在、这台网关的钥匙打不开（重装 / 换了 state 卷）—— 明说，别等投递失败。
    out["secret_stale"] = secret_box.is_stale(t.get("secret_enc", "")) or (
        bool(t.get("webhook_url_enc")) and not url)
    return out


def _with_secrets(t: dict[str, Any]) -> dict[str, Any]:
    return {**t, "secret": secret_box.decrypt(t.get("secret_enc", "")),
            "webhook_url": secret_box.decrypt(str(t.get("webhook_url_enc") or ""))}


# ---- public API ----------------------------------------------------------

async def get_config(*, redact: bool = True) -> dict[str, Any]:
    cfg, _ = await _read_doc(strict=False)
    targets = cfg.get("targets", [])
    return {**cfg,
            "targets": [_redact_target(t) for t in targets] if redact else targets,
            "smtp": _redact_smtp(cfg.get("smtp") or {}) if redact else (cfg.get("smtp") or {}),
            "channels": list(CHANNELS)}


async def save_schedule(schedule: dict[str, Any]) -> dict[str, Any]:
    periods = _validate_periods(schedule.get("periods", []))
    try:
        hour = int(schedule.get("hour", 9))
    except (TypeError, ValueError):
        raise ApiError("hour_not_int")
    if not 0 <= hour <= 23:
        raise ApiError("hour_out_of_range")
    tz = (schedule.get("tz") or "Asia/Shanghai").strip() or "Asia/Shanghai"
    from .. import settings as gw_settings
    try:
        gw_settings.parse_tz(tz, "tz")
    except Exception:  # noqa: BLE001
        raise ApiError("invalid_request", reason=f"tz={tz!r}")
    cfg, ver = await _read_doc()
    cfg["schedule"] = {"periods": periods, "hour": hour, "tz": tz}
    await _write_doc(cfg, ver)
    return await get_config()


async def upsert_target(target: dict[str, Any]) -> dict[str, Any]:
    """Create (no id) or update (existing id). On update a blank ``secret`` /
    ``webhook_url`` keeps the stored one; ``clear_secret`` wipes the secret."""
    cfg, ver = await _read_doc()
    targets = cfg.get("targets", [])
    tid = (target.get("id") or "").strip()
    channel = _validate_target_input(target, url_optional=bool(tid))
    now = _now()
    record: dict[str, Any] = {
        "channel": channel,
        "name": target["name"].strip(),
        "periods": _validate_periods(target.get("periods", [])),
        "findings": bool(target.get("findings", False)),
        "finding_severity": (target.get("finding_severity") or _DEFAULT_SEVERITY).lower(),
        "escalations": bool(target.get("escalations", True)),
        "enabled": bool(target.get("enabled", True)),
    }
    if channel == "email":
        record["recipients"] = _validate_recipients(target.get("recipients"))

    idx = next((i for i, t in enumerate(targets) if t.get("id") == tid), -1) if tid else -1
    if tid and idx < 0:
        raise ApiError("notify_target_not_found", 404)
    existing = targets[idx] if idx >= 0 else {}
    if target.get("secret"):
        record["secret_enc"] = secret_box.encrypt(str(target["secret"]))
    elif target.get("clear_secret"):
        record["secret_enc"] = ""
    else:
        record["secret_enc"] = existing.get("secret_enc", "")
    if channel != "email":
        fresh = (target.get("webhook_url") or "").strip()
        record["webhook_url_enc"] = secret_box.encrypt(fresh) if fresh else existing.get("webhook_url_enc", "")
    record["id"] = tid or secrets.token_hex(6)
    record["created_at"] = existing.get("created_at", now)
    record["updated_at"] = now
    if idx >= 0:
        targets[idx] = record
    else:
        targets.append(record)
    cfg["targets"] = targets
    await _write_doc(cfg, ver)
    return await get_config()


async def delete_target(target_id: str) -> bool:
    cfg, ver = await _read_doc()
    targets = cfg.get("targets", [])
    remaining = [t for t in targets if t.get("id") != target_id]
    if len(remaining) == len(targets):
        return False
    cfg["targets"] = remaining
    await _write_doc(cfg, ver)
    return True


async def get_target_raw(target_id: str) -> dict[str, Any] | None:
    """Full target incl. decrypted secrets (outbox / test-send). Never via HTTP."""
    cfg, _ = await _read_doc(strict=False)
    for t in cfg.get("targets", []):
        if t.get("id") == target_id:
            return _with_secrets(t)
    return None


async def targets_for_period(period: str) -> list[dict[str, Any]]:
    """Enabled targets subscribed to ``period`` reports (secrets decrypted)."""
    cfg, _ = await _read_doc(strict=False)
    return [_with_secrets(t) for t in cfg.get("targets", [])
            if t.get("enabled") and period in (t.get("periods") or [])]


async def targets_for_finding(severity: str, *, escalation: bool = False) -> list[dict[str, Any]]:
    """Enabled targets for one push (D32). An escalation goes to targets with
    ``escalations`` on (missing = on); an investigation finding to targets
    subscribed to ``findings`` at or below ``severity``."""
    cfg, _ = await _read_doc(strict=False)
    rank = sev_rank(severity)

    def wants(t: dict[str, Any]) -> bool:
        if escalation:
            return bool(t.get("escalations", True))
        return bool(t.get("findings")) and sev_rank(t.get("finding_severity")) <= rank

    return [_with_secrets(t) for t in cfg.get("targets", []) if t.get("enabled") and wants(t)]


# ---- SMTP（全局一份） ------------------------------------------------------

def _redact_smtp(smtp: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in smtp.items() if k != "password_enc"}
    out["password_set"] = bool(smtp.get("password_enc"))
    out["password_stale"] = secret_box.is_stale(smtp.get("password_enc", ""))
    return out


def _validate_smtp(smtp: dict[str, Any]) -> None:
    if not (smtp.get("host") or "").strip():
        raise ApiError("smtp_host_required")
    try:
        port = int(smtp.get("port") or 0)
    except (TypeError, ValueError):
        raise ApiError("smtp_port_not_int")
    if not 1 <= port <= 65535:
        raise ApiError("smtp_port_out_of_range")
    sec = (smtp.get("security") or "starttls").lower()
    if sec not in _SMTP_SECURITY:
        raise ApiError("smtp_security_invalid", value=sec, choices=', '.join(_SMTP_SECURITY))
    frm = (smtp.get("from_addr") or "").strip()
    if not _EMAIL_RE.match(frm):
        raise ApiError("smtp_from_invalid", value=repr(frm))


async def save_smtp(smtp: dict[str, Any]) -> dict[str, Any]:
    """空密码 = 保持原样（界面不回传密码），显式 clear_password 才清。换了服务器
    还留空密码会被拒绝 —— 否则下一封信会带着旧密码去登录新服务器。"""
    _validate_smtp(smtp)
    cfg, ver = await _read_doc()
    existing = cfg.get("smtp") or {}
    record = {
        "host": smtp["host"].strip(),
        "port": int(smtp["port"]),
        "security": (smtp.get("security") or "starttls").lower(),
        "username": (smtp.get("username") or "").strip(),
        "from_addr": smtp["from_addr"].strip(),
        "from_name": (smtp.get("from_name") or "").strip(),
    }
    if smtp.get("password"):
        record["password_enc"] = secret_box.encrypt(str(smtp["password"]))
    elif smtp.get("clear_password"):
        record["password_enc"] = ""
    elif existing.get("password_enc") and (
        (existing.get("host") or "").lower() != record["host"].lower()
        or existing.get("port") != record["port"]
    ):
        raise ApiError("secret_reentry_required")
    else:
        record["password_enc"] = existing.get("password_enc", "")
    cfg["smtp"] = record
    await _write_doc(cfg, ver)
    return await get_config()


async def get_smtp_raw() -> dict[str, Any]:
    """含明文密码，只给发信路径用，绝不经 HTTP 出去。"""
    cfg, _ = await _read_doc(strict=False)
    smtp = dict(cfg.get("smtp") or {})
    smtp["password"] = secret_box.decrypt(smtp.get("password_enc", ""))
    return smtp
