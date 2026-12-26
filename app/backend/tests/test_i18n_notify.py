# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notification templates follow the output language (see output_lang)."""
import contextvars


import pytest
from fastapi.testclient import TestClient

from backend import main, output_lang, user_state
from backend.notify import dingtalk, email, feishu, outbox
from backend.notify.payload import from_finding, from_report

FINDING = {"severity": "critical", "title": "Uplink down", "instance": "core-01",
           "summary": "core-01 uplink to wan-01 is down", "recommended_actions": ["check optics"]}
REPORT = {"period": "daily", "label": "Last 24 hours",
          "summary": {"alerts": {"total": 3, "severity": {"critical": 1, "warning": 2}},
                      "availability": {"avg_reachability": 0.995}},
          "end_at": "2026-09-28T00:00:00"}


def _in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()
    return contextvars.Context().run(run)


def test_finding_payload_labels_follow_language():
    en = _in("en", lambda: from_finding(FINDING, base_url="https://rst"))
    zh = _in("zh", lambda: from_finding(FINDING, base_url="https://rst"))
    assert en.heading == "AI finding · Uplink down"
    assert [k for k, _ in en.fields][:3] == ["Severity", "Affected", "Conclusion"]
    assert zh.heading == "AI 调查结论 · Uplink down"
    assert [k for k, _ in zh.fields][:3] == ["严重度", "影响对象", "结论"]


def test_fallback_title_follows_language():
    assert _in("en", lambda: from_finding({}).subject) == "Investigation finding"
    assert _in("zh", lambda: from_finding({}).subject) == "调查结论"


def test_feishu_card_in_english():
    card = _in("en", lambda: feishu.render(from_finding(FINDING, base_url="https://rst")))
    text = str(card)
    assert "**Severity**: CRITICAL" in text and "View in RST" in text
    assert "严重度" not in text and "在产品中查看" not in text


def test_dingtalk_in_chinese():
    body = _in("zh", lambda: dingtalk.render(from_finding(FINDING, base_url="https://rst")))
    assert "**影响对象**：core-01" in body["markdown"]["text"]
    assert "[在产品中查看](https://rst/v2/analysis)" in body["markdown"]["text"]


def test_report_email_subject_and_body():
    en = _in("en", lambda: email.render(from_report(REPORT, base_url="https://rst")))
    assert en["subject"] == "[RST] Network daily report · Last 24 hours · 2026-09-28"
    assert "Device reachability" in en["text"] and "View in console: https://rst/v2/reports" in en["text"]
    zh = _in("zh", lambda: email.render(from_report(REPORT, base_url="https://rst")))
    assert zh["subject"] == "[RST] 网络运维日报 · Last 24 hours · 2026-09-28"
    assert "设备可达率" in zh["text"]


@pytest.fixture
def escalations(monkeypatch):
    sent = []

    async def fake_dispatch(finding, _ref, **_kw):
        sent.append(finding)
        return 1

    async def no_store(*_a, **_k):
        return None
    monkeypatch.setattr(user_state, "put", no_store)
    monkeypatch.setattr(outbox, "dispatch_finding", fake_dispatch)
    return sent


@pytest.mark.parametrize("lang, title, summary", [
    ("en", "[Escalated #2] Alert cluster", "Escalated. On-call, please follow up."),
    ("zh", "[升级 #2] 告警聚类", "已升级，请值班跟进。"),
])
def test_escalation_notice_follows_ui_cookie(escalations, lang, title, summary):
    # Through the real middleware: the rst_lang cookie decides the notice's language.
    client = TestClient(main.app, cookies={output_lang.COOKIE: lang})
    r = client.post("/api/triage/escalate", json={"cluster": {"cluster_id": "c1", "priority_rank": 2}})
    assert r.status_code == 200, r.text
    assert escalations[0]["title"] == title
    assert escalations[0]["summary"] == summary
