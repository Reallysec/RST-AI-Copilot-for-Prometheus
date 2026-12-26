# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Copilot-managed Prometheus rules: check → store → write the rule file →
hot reload → version history → rollback.

Rule files live in RST_PROM_RULES_DIR, a directory Prometheus also reads
(`rule_files: [<dir>/*.yml]`). Copilot writes only its own files there (hard
rule 7):

    rst-copilot-generated.yml   rules approved on the alert-rules page
    rst-network-pack.yml        the network rule pack (rule_pack.py)

Every write goes through `write_and_reload`: write atomically, POST /-/reload,
and if Prometheus refuses the file, put the previous content back (and reload
again) before raising. A rule therefore never ends up half-deployed: either
Prometheus loaded it, or the disk is as it was.

Approval is single-person (decision 4a): any operator or admin. Viewers never
get here — these are POST/DELETE routes behind the read-only role gate.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
from pathlib import Path
from typing import Any

import yaml

from . import db, prom_client
from .validator import check_unmasked

GENERATED_FILE = "rst-copilot-generated.yml"
GENERATED_GROUP = "rst-copilot-generated"
_HEADER = "# Managed by RST AI Copilot for Prometheus. Do not edit by hand: changes are overwritten.\n"

# One writer at a time per process: file write + reload + DB status must not
# interleave. ponytail: process-local lock; a DB advisory lock if the gateway
# ever runs more than one replica writing the same directory.
write_lock = asyncio.Lock()


class RulesDirMissing(Exception):
    pass


class ReloadFailed(Exception):
    """Prometheus did not accept the new files; the previous content is back."""


def rules_dir() -> Path:
    raw = os.environ.get("RST_PROM_RULES_DIR", "").strip()
    if not raw:
        raise RulesDirMissing("RST_PROM_RULES_DIR is not set")
    return Path(raw)


def dir_status() -> dict[str, Any]:
    try:
        d = rules_dir()
    except RulesDirMissing:
        return {"dir": None, "writable": False}
    try:
        d.mkdir(parents=True, exist_ok=True)
        return {"dir": str(d), "writable": os.access(d, os.W_OK)}
    except OSError:
        return {"dir": str(d), "writable": False}


# ───────────────────────────── structure check ─────────────────────────────
# The checks promtool's rulefmt makes on one rule, plus the product's severity
# convention (D4). Template syntax in labels/annotations is Go's; Prometheus
# checks it on reload, and a refusal there rolls the file back.

_METRIC_NAME = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_LABEL_NAME = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_DURATION = re.compile(r"^(?:\d+(?:ms|s|m|h|d|w|y))+$")
_ALERT_KEYS = {"alert", "expr", "for", "keep_firing_for", "labels", "annotations"}
_RECORD_KEYS = {"record", "expr", "labels"}
SEVERITIES = ("critical", "warning")


def check_rule(rule: Any) -> list[str]:
    """Problems with one rule object; empty list = well-formed."""
    if not isinstance(rule, dict):
        return ["rule must be an object"]
    errs: list[str] = []
    is_alert, is_record = bool(rule.get("alert")), bool(rule.get("record"))
    if is_alert == is_record:
        return ["exactly one of 'alert' or 'record' is required"]
    allowed = _ALERT_KEYS if is_alert else _RECORD_KEYS
    errs += [f"unknown field '{k}'" for k in rule if k not in allowed]
    if is_record and not _METRIC_NAME.match(str(rule["record"])):
        errs.append(f"record name '{rule['record']}' is not a valid metric name")
    if is_alert and (not isinstance(rule["alert"], str) or len(rule["alert"]) > 200):
        errs.append("alert name must be a string of at most 200 characters")
    if not isinstance(rule.get("expr"), str) or not rule["expr"].strip():
        errs.append("'expr' is required")
    for k in ("for", "keep_firing_for"):
        if k in rule and not _DURATION.match(str(rule[k])):
            errs.append(f"'{k}' is not a duration (e.g. 5m, 1h30m)")
    for k in ("labels", "annotations"):
        m = rule.get(k)
        if m is None:
            continue
        if not isinstance(m, dict):
            errs.append(f"'{k}' must be a map")
            continue
        for name, val in m.items():
            if not _LABEL_NAME.match(str(name)) or str(name).startswith("__"):
                errs.append(f"{k} name '{name}' is invalid")
            if not isinstance(val, str):
                errs.append(f"{k} '{name}' must be a string")
    if is_alert and (rule.get("labels") or {}).get("severity") not in SEVERITIES:
        errs.append("labels.severity must be 'critical' or 'warning'")
    return errs


async def validate(rule: Any) -> dict[str, Any]:
    """Structure check, then the expression against the real Prometheus.
    `unverified` = Prometheus could not be asked; approval refuses that."""
    errs = check_rule(rule)
    if errs:
        return {"ok": False, "errors": errs, "unverified": False}
    try:
        check_unmasked(rule["expr"])
    except ValueError as e:
        return {"ok": False, "errors": [str(e)], "unverified": False}
    v = await prom_client.validate(rule["expr"])
    if not v["ok"]:
        return {"ok": False, "errors": [f"expr: {v['error']}"], "unverified": False}
    return {"ok": True, "errors": [], "unverified": bool(v["unverified"]),
            "formatted": v.get("formatted")}


# ───────────────────────────── file + reload ─────────────────────────────


_KEY_ORDER = ("alert", "record", "expr", "for", "keep_firing_for", "labels", "annotations")


def render(rules: list[dict[str, Any]], group: str = GENERATED_GROUP) -> str:
    # JSONB does not keep key order; write rules the way people read them.
    rules = [{k: r[k] for k in _KEY_ORDER if k in r} for r in rules]
    groups = [{"name": group, "rules": rules}] if rules else []
    return _HEADER + yaml.safe_dump({"groups": groups}, allow_unicode=True, sort_keys=False,
                                    default_flow_style=False)


def _write(path: Path, content: str | None) -> None:
    if content is None:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


async def write_and_reload(filename: str, content: str | None) -> None:
    """Replace (or with None, delete) one rule file and reload Prometheus.
    Caller holds `write_lock`. On refusal: restore, reload, raise ReloadFailed."""
    d = rules_dir()
    d.mkdir(parents=True, exist_ok=True)
    path = d / filename
    previous = path.read_text(encoding="utf-8") if path.exists() else None
    _write(path, content)
    try:
        await prom_client.reload()
    except prom_client.SourceError as e:
        _write(path, previous)
        try:
            await prom_client.reload()
        except prom_client.SourceError:
            pass  # the restored file was loaded before; nothing more to do
        raise ReloadFailed(str(e)) from e


# ───────────────────────────── store ─────────────────────────────

_COLS = "id, name, kind, rule, status, source, question, created_by, created_at, reviewed_by, reviewed_at"


def _iso(r: dict[str, Any]) -> dict[str, Any]:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}


def insert(rule: dict[str, Any], *, source: str, question: str | None, actor: str | None) -> dict:
    rid = "r_" + secrets.token_hex(6)
    kind = "alerting" if rule.get("alert") else "recording"
    rows = db.rows(
        f"INSERT INTO rst_alert_rules (id, name, kind, rule, status, source, question, created_by)"
        f" VALUES (%s,%s,%s,%s,'pending',%s,%s,%s) RETURNING {_COLS}",
        (rid, rule.get("alert") or rule.get("record"), kind, db.Json(rule), source, question, actor))
    return _iso(rows[0])


def get(rid: str) -> dict[str, Any] | None:
    rows = db.rows(f"SELECT {_COLS} FROM rst_alert_rules WHERE id = %s", (rid,))
    return _iso(rows[0]) if rows else None


def list_rules(status: str | None = None) -> list[dict[str, Any]]:
    if status:
        rows = db.rows(f"SELECT {_COLS} FROM rst_alert_rules WHERE status = %s"
                       " ORDER BY created_at DESC", (status,))
    else:
        rows = db.rows(f"SELECT {_COLS} FROM rst_alert_rules WHERE status <> 'rejected'"
                       " ORDER BY created_at DESC LIMIT 500")
    return [_iso(r) for r in rows]


def active() -> list[dict[str, Any]]:
    return [_iso(r) for r in db.rows(
        f"SELECT {_COLS} FROM rst_alert_rules WHERE status = 'active' ORDER BY created_at")]


def set_status(rid: str, status: str, actor: str | None) -> None:
    db.run("UPDATE rst_alert_rules SET status=%s, reviewed_by=%s, reviewed_at=now() WHERE id=%s",
           (status, actor, rid))


def apply_active_set(ids: list[str], actor: str | None) -> None:
    """Make exactly `ids` active (rollback): others that were active → removed."""
    with db.transaction() as conn:
        conn.execute("UPDATE rst_alert_rules SET status='removed', reviewed_by=%s, reviewed_at=now()"
                     " WHERE status='active' AND NOT (id = ANY(%s))", (actor, ids))
        conn.execute("UPDATE rst_alert_rules SET status='active', reviewed_by=%s, reviewed_at=now()"
                     " WHERE id = ANY(%s)", (actor, ids))


def record_version(action: str, ids: list[str], content: str, actor: str | None,
                   note: str | None = None) -> int:
    rows = db.run("INSERT INTO rst_alert_rule_versions (action, rule_ids, content, actor, note)"
                  " VALUES (%s,%s,%s,%s,%s) RETURNING version",
                  (action, db.Json(ids), content, actor, note), fetch=True)
    return int(rows[0][0])


def versions(limit: int = 50) -> list[dict[str, Any]]:
    return [_iso(r) for r in db.rows(
        "SELECT version, action, rule_ids, actor, note, created_at FROM rst_alert_rule_versions"
        " ORDER BY version DESC LIMIT %s", (limit,))]


def get_version(version: int) -> dict[str, Any] | None:
    rows = db.rows("SELECT * FROM rst_alert_rule_versions WHERE version = %s", (version,))
    return _iso(rows[0]) if rows else None
