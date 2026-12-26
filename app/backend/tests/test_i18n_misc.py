# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Fixed user-facing backend text follows the UI language (output_lang.t)."""
import contextvars

from backend import analysis_store, output_lang


def _run_in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()

    return contextvars.Context().run(run)


def test_analysis_record_title_follows_language():
    doc = {"clusters": [], "total_clusters": 3}
    assert _run_in("en", lambda: analysis_store._derive("triage", doc)["title"]) == "Triage of 3 clusters"
    assert _run_in("zh", lambda: analysis_store._derive("triage", doc)["title"]) == "3 个 cluster 分诊"
    assert _run_in("en", lambda: analysis_store._derive("result_explain", {})["title"]) == "Result interpretation"
