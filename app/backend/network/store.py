# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Inventory storage (PostgreSQL via `db`). Sync functions; routes call them
through `asyncio.to_thread`.

Ownership of a field: discovery fills everything it can, but a field the
operator set (hand edit or CSV) is recorded in `pinned` and discovery leaves it
alone from then on. That is what lets "auto-discover" and "the customer's CMDB
is the truth" coexist without one silently undoing the other.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Iterable

from .. import db

EDITABLE = ("hostname", "mgmt_ip", "vendor", "model", "role", "site", "rack", "owner",
            "ha_configured", "monitored")
# Filled by discovery (subset of EDITABLE plus SNMP identity).
DISCOVERED = ("hostname", "vendor", "model", "role", "site", "sys_object_id", "sys_descr")
POLICIES = ("default", "critical", "ignore")

CSV_COLUMNS = ("hostname", "vendor", "role", "site", "model", "mgmt_ip", "sys_object_id",
               "monitored", "owner", "rack", "ha_configured")

_DEVICE_COLS = ("instance, hostname, mgmt_ip, vendor, model, role, site, rack, owner, "
                "sys_object_id, sys_descr, ha_configured, monitored, source, pinned, "
                "last_seen, created_at, updated_at")


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on", "是")


# ───────────────────────────── devices ─────────────────────────────


def list_devices() -> list[dict[str, Any]]:
    return db.rows(
        f"SELECT {_DEVICE_COLS}, "
        " (SELECT count(*) FROM net_interfaces i WHERE i.instance = d.instance) AS interface_count "
        "FROM net_devices d ORDER BY instance"
    )


def get_device(instance: str) -> dict[str, Any] | None:
    out = db.rows(f"SELECT {_DEVICE_COLS} FROM net_devices WHERE instance = %s", (instance,))
    return out[0] if out else None


def device_names() -> list[str]:
    """Every instance label and sysName in the inventory."""
    return [n for r in db.rows("SELECT instance, hostname FROM net_devices")
            for n in (r["instance"], r["hostname"]) if n]


def get_devices(instances: Iterable[str]) -> dict[str, dict[str, Any]]:
    names = list({i for i in instances if i})
    if not names:
        return {}
    out = db.rows(f"SELECT {_DEVICE_COLS} FROM net_devices WHERE instance = ANY(%s)", (names,))
    return {r["instance"]: r for r in out}


def _clean_fields(fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in EDITABLE:
        if k not in fields or fields[k] is None:
            continue
        out[k] = _bool(fields[k]) if k in ("ha_configured", "monitored") else str(fields[k]).strip()
    return out


def create_device(instance: str, fields: dict[str, Any], *, source: str = "manual") -> dict[str, Any]:
    clean = _clean_fields(fields)
    cols = ["instance", "source", "pinned", *clean]
    vals = [instance, source, list(clean), *clean.values()]
    db.run(
        f"INSERT INTO net_devices ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
        tuple(vals),
    )
    return get_device(instance) or {}


def update_device(instance: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    """Hand edit: the touched fields become pinned."""
    clean = _clean_fields(fields)
    if not clean:
        return get_device(instance)
    sets = ", ".join(f"{k} = %s" for k in clean)
    n = db.rowcount(
        f"UPDATE net_devices SET {sets}, "
        " pinned = ARRAY(SELECT DISTINCT unnest(pinned || %s::text[])), updated_at = now() "
        "WHERE instance = %s",
        (*clean.values(), list(clean), instance),
    )
    return get_device(instance) if n else None


def delete_device(instance: str) -> bool:
    return db.rowcount("DELETE FROM net_devices WHERE instance = %s", (instance,)) > 0


def upsert_discovered(devices: list[dict[str, Any]]) -> dict[str, int]:
    """Discovery result → table. Pinned fields keep their value, and an empty
    discovered value (SNMP down this round) never blanks a known one."""
    created = updated = 0
    sets = ", ".join(
        f"{k} = CASE WHEN '{k}' = ANY(net_devices.pinned) THEN net_devices.{k} "
        f"ELSE COALESCE(NULLIF(EXCLUDED.{k}, ''), net_devices.{k}) END"
        for k in DISCOVERED
    )
    with db.transaction() as conn:
        for d in devices:
            vals = [d["instance"], *(str(d.get(k) or "") for k in DISCOVERED)]
            row = conn.execute(
                f"INSERT INTO net_devices (instance, {', '.join(DISCOVERED)}, source, last_seen) "
                f"VALUES (%s, {', '.join(['%s'] * len(DISCOVERED))}, 'discovered', now()) "
                f"ON CONFLICT (instance) DO UPDATE SET {sets}, last_seen = now(), updated_at = now() "
                "RETURNING (xmax = 0) AS inserted",
                tuple(vals),
            ).fetchone()
            if row and row[0]:
                created += 1
            else:
                updated += 1
    return {"created": created, "updated": updated}


# ───────────────────────────── interfaces ─────────────────────────────


def list_interfaces(instance: str) -> list[dict[str, Any]]:
    return db.rows(
        "SELECT instance, if_index, if_name, if_alias, speed_mbps, admin_status, oper_status, "
        " policy, updated_at FROM net_interfaces WHERE instance = %s "
        "ORDER BY length(if_index), if_index",
        (instance,),
    )


def all_interfaces() -> list[dict[str, Any]]:
    return db.rows("SELECT instance, if_index, if_name, if_alias, admin_status, policy FROM net_interfaces")


def replace_interfaces(instance: str, interfaces: list[dict[str, Any]]) -> int:
    """Sync one device's interface table with what Prometheus sees. Interfaces
    that vanished are dropped unless the operator gave them a policy."""
    with db.transaction() as conn:
        for i in interfaces:
            conn.execute(
                "INSERT INTO net_interfaces (instance, if_index, if_name, if_alias, speed_mbps, "
                " admin_status, oper_status) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (instance, if_index) DO UPDATE SET if_name = EXCLUDED.if_name, "
                " if_alias = EXCLUDED.if_alias, speed_mbps = EXCLUDED.speed_mbps, "
                " admin_status = EXCLUDED.admin_status, oper_status = EXCLUDED.oper_status, "
                " updated_at = now()",
                (instance, str(i["if_index"]), i.get("if_name") or "", i.get("if_alias") or "",
                 i.get("speed_mbps"), i.get("admin_status"), i.get("oper_status")),
            )
        conn.execute(
            "DELETE FROM net_interfaces WHERE instance = %s AND policy = 'default' "
            "AND NOT (if_index = ANY(%s))",
            (instance, [str(i["if_index"]) for i in interfaces]),
        )
    return len(interfaces)


def set_interface_policy(instance: str, if_index: str, policy: str) -> bool:
    if policy not in POLICIES:
        raise ValueError(policy)
    return db.rowcount(
        "UPDATE net_interfaces SET policy = %s, updated_at = now() "
        "WHERE instance = %s AND if_index = %s",
        (policy, instance, str(if_index)),
    ) > 0


def interface_policies() -> list[dict[str, Any]]:
    return db.rows(
        "SELECT instance, if_index, if_name, policy FROM net_interfaces "
        "WHERE policy <> 'default' ORDER BY instance, if_index"
    )


# ───────────────────────────── session capacity ─────────────────────────────


def list_capacities() -> list[dict[str, Any]]:
    return db.rows(
        "SELECT model, max_sessions, builtin, updated_at FROM net_session_capacity ORDER BY lower(model)"
    )


def set_capacity(model: str, max_sessions: int) -> None:
    db.run(
        "INSERT INTO net_session_capacity (model, max_sessions, builtin) VALUES (%s, %s, FALSE) "
        "ON CONFLICT ((lower(model))) DO UPDATE SET max_sessions = EXCLUDED.max_sessions, "
        " builtin = FALSE, updated_at = now()",
        (model.strip(), int(max_sessions)),
    )


def delete_capacity(model: str) -> bool:
    return db.rowcount("DELETE FROM net_session_capacity WHERE lower(model) = lower(%s)", (model,)) > 0


def device_capacities() -> list[dict[str, Any]]:
    """Firewalls whose model has a configured capacity (D2: no capacity, no series)."""
    return db.rows(
        "SELECT d.instance, c.max_sessions FROM net_devices d "
        "JOIN net_session_capacity c ON lower(c.model) = lower(d.model) "
        "WHERE d.role = 'firewall' ORDER BY d.instance"
    )


def ha_flags() -> list[dict[str, Any]]:
    return db.rows("SELECT instance, ha_configured FROM net_devices ORDER BY instance")


# ───────────────────────────── CSV ─────────────────────────────


_CSV_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _csv_plain(v: str) -> str:
    return v[1:] if v[:1] == "'" and v[1:2] in _CSV_FORMULA else v


def parse_csv(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows keyed by CSV_COLUMNS (unknown columns ignored). `hostname` is the
    instance. Returns (rows, errors)."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames or "hostname" not in [f.strip() for f in reader.fieldnames]:
        return [], ["missing column: hostname"]
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for n, raw in enumerate(reader, start=2):
        r = {(k or "").strip(): _csv_plain((v or "").strip()) for k, v in raw.items() if k}
        if not r.get("hostname"):
            errors.append(f"line {n}: empty hostname")
            continue
        rows.append({k: r[k] for k in CSV_COLUMNS if k in r and r[k] != ""})
    return rows, errors


def import_rows(rows: list[dict[str, Any]]) -> dict[str, int]:
    """CSV import: every non-empty cell is an operator statement → pinned."""
    created = updated = 0
    for r in rows:
        instance = r["hostname"]
        fields = {k: v for k, v in r.items() if k in EDITABLE}
        sys_oid = r.get("sys_object_id")
        if get_device(instance):
            update_device(instance, fields)
            updated += 1
        else:
            create_device(instance, fields, source="csv")
            created += 1
        if sys_oid:
            db.run("UPDATE net_devices SET sys_object_id = %s WHERE instance = %s AND sys_object_id = ''",
                   (sys_oid, instance))
    return {"created": created, "updated": updated}


def _csv_cell(v: Any) -> Any:
    """A device controls its own sysLocation: keep a spreadsheet from running
    `=HYPERLINK(...)`. Same rule as escapeCell in the frontend; undone on import."""
    return "'" + v if isinstance(v, str) and v[:1] in _CSV_FORMULA else (v or "")


def export_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for d in list_devices():
        row = []
        for k in CSV_COLUMNS:
            v = d.get("instance" if k == "hostname" else k)
            row.append(("yes" if v else "no") if isinstance(v, bool) else _csv_cell(v))
        w.writerow(row)
    return buf.getvalue()
