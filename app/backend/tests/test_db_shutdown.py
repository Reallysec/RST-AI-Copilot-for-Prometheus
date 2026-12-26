# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""An open pool at interpreter exit must be closed by atexit, not by the GC
(Python 3.14: PythonFinalizationError: cannot join thread at interpreter shutdown)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_open_pool_is_closed_before_interpreter_shutdown():
    url = os.environ.get("RST_TEST_PG_URL", "").strip()
    if not url:
        pytest.skip("needs RST_TEST_PG_URL")
    code = "from backend import db; assert db.rows('SELECT 1 AS x') == [{'x': 1}]"
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2],
                       env={**os.environ, "RST_DB_URL": url}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "PythonFinalizationError" not in r.stderr and "Exception ignored" not in r.stderr, r.stderr
