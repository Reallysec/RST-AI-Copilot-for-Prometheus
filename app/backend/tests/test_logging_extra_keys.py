# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""`logger.info(..., extra={"created": ...})` raises KeyError at runtime: the key
belongs to LogRecord. The scheduled device discovery died that way after every
successful run (found by the e2e stack). Scan every logging call for it."""
from __future__ import annotations

import ast
import logging
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent
_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
_LEVELS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}


def test_no_logging_call_overwrites_a_logrecord_attribute():
    bad = []
    for path in _BACKEND.rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in _LEVELS):
                continue
            for kw in node.keywords:
                if kw.arg == "extra" and isinstance(kw.value, ast.Dict):
                    for k in kw.value.keys:
                        if isinstance(k, ast.Constant) and k.value in _RESERVED:
                            bad.append(f"{path.relative_to(_BACKEND)}:{node.lineno} {k.value!r}")
    assert not bad, bad
