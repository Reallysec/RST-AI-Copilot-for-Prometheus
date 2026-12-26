# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Report headings and labels follow the UI language at render time (see output_lang)."""
import contextvars

from backend import output_lang, report_agg, report_render

CTX = {
    "period": "daily", "label": "L", "generated_at": "g", "start_at": "s", "end_at": "e",
    "alerts": {"total": 3, "severity": {"critical": 1, "warning": 2}, "top_alerts": [],
               "top_devices": [], "timeline": [], "firing_now": None, "degraded": None},
    "links": {"links": [], "degraded": None},
    "errors": {"errors": [], "discards": [], "degraded": None},
    "availability": {"devices": 0, "avg_reachability": None, "avg_snmp": None, "worst": [],
                     "degraded": "boom"},
    "capacity": {"links": [], "firewalls": [], "horizon_days": 7, "degraded": None},
    "findings": {"total": 0, "by_kind": {}, "items": [], "degraded": None},
}

def _render_in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()

    return contextvars.Context().run(run)


def test_ops_report_in_english():
    md = _render_in("en", lambda: report_render.assemble_markdown(CTX))
    assert "# Network operations daily report · L" in md
    assert "## 1. Summary" in md and "- **Alerts fired**: 3 (critical 1 · warning 2)" in md
    assert "## 5. Device availability" in md and "does not reflect reality" in md
    assert not any("一" <= ch <= "鿿" for ch in md)


def test_ops_report_in_chinese():
    md = _render_in("zh", lambda: report_render.assemble_markdown(CTX))
    assert "# 网络运维日报 · L" in md
    assert "## 一、摘要" in md and "- **告警触发**：3（严重 1 · 警告 2）" in md


def test_degraded_source_label_follows_language():
    en = _render_in("en", lambda: report_agg.collect_degraded(CTX))
    zh = _render_in("zh", lambda: report_agg.collect_degraded(CTX))
    assert en == [{"source": "availability", "label": "Device availability", "reason": "boom"}]
    assert zh[0]["label"] == "设备可用率"
