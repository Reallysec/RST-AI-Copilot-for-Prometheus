# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Vendor / model / role recognition from SNMP system-group values.

Vendor: longest `sysObjectID` prefix in `content/network/vendors.yaml`, matched
on OID-arc boundaries ("1.3.6.1.4.1.9" must not claim "1.3.6.1.4.1.9072...").
Model / role are best-effort guesses; a target label or a hand edit wins.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

VENDORS_FILE = Path(__file__).resolve().parent.parent / "content" / "network" / "vendors.yaml"
ROLES = ("core", "aggregation", "access", "border", "firewall")


@lru_cache(maxsize=1)
def _table() -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
    doc = yaml.safe_load(VENDORS_FILE.read_text(encoding="utf-8")) or {}
    prefixes: list[tuple[str, dict[str, Any]]] = []
    for v in doc.get("vendors") or []:
        for p in v.get("sysobjectid_prefixes") or []:
            prefixes.append((str(p).strip("."), v))
    prefixes.sort(key=lambda pv: len(pv[0].split(".")), reverse=True)
    return prefixes, doc.get("fallback") or {"id": "generic", "tier": 0}


def vendors() -> list[dict[str, Any]]:
    """Every vendor entry plus the fallback (for UI pickers)."""
    prefixes, fallback = _table()
    seen: dict[str, dict[str, Any]] = {}
    for _, v in prefixes:
        seen.setdefault(v["id"], v)
    return [*seen.values(), fallback]


def identify_vendor(sys_object_id: str | None) -> dict[str, Any]:
    """Vendor entry for an OID, or the fallback. Leading dot / "iso." tolerated."""
    prefixes, fallback = _table()
    oid = (sys_object_id or "").strip().lstrip(".")
    if oid.startswith("iso."):
        oid = "1." + oid[4:]
    for p, v in prefixes:  # longest first
        if oid == p or oid.startswith(p + "."):
            return v
    return fallback


# First match wins. Each regex captures the model from sysDescr.
# ponytail: sysDescr only. Cisco IOS-XE, ASA, Sangfor, Hillstone and Check Point
# do not put the model there; ENTITY-MIB entPhysicalModelName would, once collected.
_MODEL_PATTERNS = [
    re.compile(r"^HUAWEI\s+(\S+)\s*$", re.M),                # Huawei VRP: last line "HUAWEI CE12804"
    re.compile(r"^H3C\s+(?!Comware)(.+?)\s*$", re.M),        # Comware: last line "H3C SecPath F1000-AI-55"
    re.compile(r"\b(FortiGate-\w+)"),
    re.compile(r"\b(PA-\d+\w*)"),
    re.compile(r"\b(SRX\d+\w*|MX\d+\w*|EX\d+[\w-]*|QFX\d+[\w-]*)\b", re.I),  # JunOS: "srx1500 internet router"
    re.compile(r"\b(ASA\s?\d{4}[\w-]*)"),
    re.compile(r"\b(C9\d{3}\w*-[\w-]+|WS-C\S+)"),
    re.compile(r"\b(ZXR10\s+[^\s,]+)"),
    re.compile(r"\b(RG-[\w-]+)"),
    re.compile(r"\b(S\d{4,5}[\w-]*|F\d{4}[\w-]*|USG\d+\w*)\b"),  # H3C / Huawei / Maipu style
    re.compile(r"\b(SG-6000-\w+)"),
    re.compile(r"\b(DCS-[\w-]+)"),
]


def guess_model(sys_descr: str | None) -> str:
    text = sys_descr or ""
    for pat in _MODEL_PATTERNS:
        m = pat.search(text)
        if m:
            model = m.group(1).strip()
            return model.upper() if pat.flags & re.I else model
    return ""


# ponytail: hostname heuristics only; LLDP-based layering is phase 6.
_ROLE_HINTS = [
    (re.compile(r"(^|[-_.])(fw|firewall|usg|asa|srx|fortigate)", re.I), "firewall"),
    (re.compile(r"(^|[-_.])(wan|border|edge|bdr|pe|isp)", re.I), "border"),
    (re.compile(r"(^|[-_.])(core|cr|spine)", re.I), "core"),
    (re.compile(r"(^|[-_.])(agg|dist|ds|leaf)", re.I), "aggregation"),
    (re.compile(r"(^|[-_.])(acc|as|access|sw)", re.I), "access"),
]
_FIREWALL_ONLY_VENDORS = {"fortinet", "paloalto", "hillstone", "checkpoint", "sangfor"}


def guess_role(name: str | None, vendor_id: str | None = None) -> str:
    if vendor_id in _FIREWALL_ONLY_VENDORS:
        return "firewall"
    for pat, role in _ROLE_HINTS:
        if pat.search(name or ""):
            return role
    return ""


def guess_site(sys_location: str | None) -> str:
    """"DC1 / Row B" → "dc1". Only the first segment; free text stays as is."""
    loc = (sys_location or "").strip()
    if not loc:
        return ""
    return re.split(r"\s*[/,;|]\s*", loc, maxsplit=1)[0].strip().lower().replace(" ", "-")
