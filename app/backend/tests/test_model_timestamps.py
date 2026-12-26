# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""模型看到的时间必须是可读的、带时区的 —— 给原始 unix 秒，模型自己换算会算错
（官网调查截图里的「~2026-05-15」就是这么来的）。"""
from backend import explain, investigate
from backend.field_masking import LabelMasker


def test_series_points_carry_iso_time_in_product_tz(monkeypatch):
    monkeypatch.setenv("RST_TIMEZONE", "+08:00")
    s = explain.summarize_series({"metric": {"instance": "sw1"},
                                  "values": [[1791446400, "1"], [1791446460.5, "2"]]})
    assert s["points"][0] == ["2026-10-08T16:00:00+08:00", "1"]
    assert s["points"][1][0] == "2026-10-08T16:01:00+08:00"


def test_alert_start_uses_the_same_timezone(monkeypatch):
    monkeypatch.setenv("RST_TIMEZONE", "+08:00")
    fa = {"labels": {"alertname": "IfDown"}, "annotations": {},
          "startsAt": "2026-10-08T08:00:00Z"}
    alert, _ = investigate.mask_evidence(LabelMasker(), fa, [])
    assert alert["startsAt"] == "2026-10-08T16:00:00+08:00"
    fa["startsAt"] = "not-a-time"
    assert investigate.mask_evidence(LabelMasker(), fa, [])[0]["startsAt"] == "not-a-time"
