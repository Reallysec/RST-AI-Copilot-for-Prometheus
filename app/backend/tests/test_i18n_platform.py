# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Platform check-up fallback reading follows the analyst's UI language."""
import asyncio
import contextvars

from backend import output_lang
from backend.platform_ops import interpret


def _run_in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()

    return contextvars.Context().run(run)


def test_interpret_healthy_and_fallback_en():
    healthy = _run_in("en", lambda: asyncio.run(interpret.interpret({"checks": [{"verdict": "ok"}]})))
    assert healthy["conclusion"] == "Every check passed; nothing needs attention."

    fb = _run_in("en", lambda: interpret._fallback([{"verdict": "fail", "title": "x"}]))
    assert fb["conclusion"].startswith("1 failing, 0 to watch")
    assert fb["actions"][0]["how"] == "Verify against the check details above."
