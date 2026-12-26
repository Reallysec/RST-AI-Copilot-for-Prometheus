# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""中立投递事件 —— 生产者产它，渠道渲染它。

原来生产者直接产飞书卡片。接第二个平台时第一个炸的就是这里：钉钉
的 markdown、企业微信的 markdown、邮件的 HTML 谁也不认飞书的 card schema，而卡片
是在生产者那儿拼好的，等于每加一个渠道就要回去改一次生产者。

现在生产者只回答「发生了什么」：标题、严重度、若干条 (标签, 值)、正文、链接。
「长什么样」归渠道。

值一律是**已经格式化好的字符串**（`1,234`、`97%`），不是原始数字 —— 千分位和百分号
是内容的一部分，不该让四个渠道各写一遍。转义则相反，归渠道：飞书要转 lark_md 的
元字符，邮件要转 HTML 实体，规则不一样。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from .. import output_lang
from ..product import APP_NAME
from ..report_render import capacity_risks

#: D4: alert severity is critical / warning only. "info" is the neutral colour
#: for reports and test messages, never an alert level.
SEVERITY_ORDER = ["info", "warning", "critical"]


@dataclass(frozen=True)
class Payload:
    #: 'report' | 'finding' —— 生产者，不是渠道
    kind: str
    #: 事件主体（"过去 24 小时" / 调查对象），渠道拿它拼自己的标题
    subject: str
    #: 完整标题（"网络运维日报 · 过去 24 小时"）
    heading: str
    severity: str
    #: (标签, 值)，顺序即展示顺序
    fields: tuple[tuple[str, str], ...] = ()
    #: 正文全文。只有邮件用得上 —— IM 卡片有 ~30KB 上限，塞不进去。
    body_md: str = ""
    #: 产品内的完整链接，空表示不给按钮
    link: str = ""
    #: 值里含不受控内容（设备上报的接口描述、模型写的建议）。渠道据此决定转义力度；
    #: 目前各渠道都是无条件转义，留着是为了让这件事在数据里是显式的。
    untrusted: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def _link(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}{path}" if base_url else ""


_URL = re.compile(r"(?i)\b(https?|ftp)://([^\s/?#<>()\[\]|\"'`]+)")


def _defang_links(text: str, base_url: str) -> str:
    """把不在白名单里的链接拆成纯文本：`https://evil.com/x` → `hxxps://evil[.]com/x`。

    调查结论是 LLM 写的，原料里有设备上报的字符串（接口描述、sysDescr）——
    一条带链接的结论推进 IM 群，平台会把裸 URL 渲染成可点。白名单只有产品自己的
    公开地址和 Grafana；其余照样能读、能复制，就是点不了。
    ponytail: 只管带 scheme 的 URL；裸域名平台也可能自动成链，真有需要再扩。
    """
    allowed = {
        (urlparse(u).hostname or "").lower()
        for u in (base_url, os.environ.get("GRAFANA_PUBLIC_URL", ""), os.environ.get("GRAFANA_URL", ""))
        if u
    } - {""}

    def _sub(m: re.Match[str]) -> str:
        host = m.group(2).rsplit("@", 1)[-1].split(":", 1)[0].lower()
        if host in allowed:
            return m.group(0)
        return f"{m.group(1).lower().replace('t', 'x', 2)}://{m.group(2).replace('.', '[.]')}"

    return _URL.sub(_sub, text)


def _pct(v: Any) -> str:
    return f"{v * 100:.1f}%" if isinstance(v, (int, float)) else "—"


def from_report(report: dict[str, Any], *, base_url: str = "") -> Payload:
    t = output_lang.t
    label = report.get("label") or report.get("period") or t("运维报告", "Operations report")
    titles = {"daily": ("网络运维日报", "Network daily report"),
              "weekly": ("网络运维周报", "Network weekly report"),
              "monthly": ("网络运维月报", "Network monthly report")}
    title = t(*titles.get(str(report.get("period")), titles["daily"]))
    s = report.get("summary") or {}
    alerts = s.get("alerts") or {}
    sev = alerts.get("severity") or {}
    av = s.get("availability") or {}
    links = (s.get("links") or {}).get("links") or []
    cap = s.get("capacity") or {}
    findings = s.get("findings") or {}

    fields: list[tuple[str, str]] = [
        (t("区间", "Range"), f"{report.get('start_at', '?')} → {report.get('end_at', '?')}"),
        (t("告警触发", "Alerts fired"),
         t(f"{alerts.get('total', 0)}（严重 {sev.get('critical', 0)} · 警告 {sev.get('warning', 0)}）",
           f"{alerts.get('total', 0)} (critical {sev.get('critical', 0)} · warning {sev.get('warning', 0)})")),
        (t("设备可达率", "Device reachability"), _pct(av.get("avg_reachability"))),
        (t("最高链路利用率", "Busiest link"),
         f"{_pct(links[0].get('peak'))} · {links[0].get('instance', '')} {links[0].get('ifName', '')}"
         if links else "—"),
        (t("容量风险", "Capacity risks"),
         t("—（容量预测是企业版功能）", "— (forecast is an Enterprise feature)") if capacity_risks(cap) is None
         else str(capacity_risks(cap))),
        (t("AI 调查/分诊", "AI investigations / triage"), str(findings.get("total", 0))),
    ]
    if report.get("degraded"):
        fields.append((t("数据不完整", "Incomplete data"),
                       "、".join(str(d.get("label")) for d in report["degraded"])))
    severity = "critical" if sev.get("critical") else "warning" if sev.get("warning") else "info"
    return Payload(
        kind="report",
        subject=str(label),
        heading=f"{title} · {label}",
        severity=severity,
        fields=tuple(fields),
        body_md=str(report.get("markdown") or ""),
        link=_link(base_url, "/v2/reports"),
        # untrusted: interface descriptions come from devices.
        untrusted=True,
        extra={"end_at": report.get("end_at", "")},
    )


def affected(finding: dict[str, Any]) -> list[Any]:
    """What a finding says is affected: an investigation calls it ``affected_targets``,
    a triage cluster ``affected_assets``."""
    v = finding.get("affected_targets") or finding.get("affected_assets")
    return v if isinstance(v, list) else []


def root_cause(finding: dict[str, Any]) -> str:
    """``root_cause`` of a triage cluster, or an investigation's ``probable_causes``,
    most likely first."""
    if finding.get("root_cause"):
        return str(finding["root_cause"])
    causes = finding.get("probable_causes")
    out = []
    for c in causes if isinstance(causes, list) else []:
        if isinstance(c, dict):
            c = output_lang.t("：", ": ").join(str(c[k]) for k in ("name", "evidence") if c.get(k))
        if c:
            out.append(str(c))
    return output_lang.t("；", "; ").join(out)


def _affected(finding: dict[str, Any]) -> str:
    ids = [str(a.get("id")) for a in affected(finding) if isinstance(a, dict) and a.get("id")]
    for k in ("instance", "device"):
        if finding.get(k):
            ids.insert(0, str(finding[k]))
    return ", ".join(dict.fromkeys(ids))[:200]


def from_finding(finding: dict[str, Any], *, base_url: str = "") -> Payload:
    """An AI conclusion (investigation / triage escalation) — the only thing
    besides reports this product pushes. Alert routing stays in Alertmanager."""
    t = output_lang.t
    severity = str(finding.get("severity") or "warning").lower()
    if severity not in ("critical", "warning"):
        severity = "warning"
    subject = str(finding.get("title") or finding.get("alertname") or finding.get("alert_type")
                  or t("调查结论", "Investigation finding"))
    fields: list[tuple[str, str]] = [(t("严重度", "Severity"), severity.upper())]
    if who := _affected(finding):
        fields.append((t("影响对象", "Affected"), who))
    for text, zh, en in ((finding.get("summary"), "结论", "Conclusion"),
                         (root_cause(finding), "根因", "Root cause")):
        if text:
            fields.append((t(zh, en), str(text)[:600]))
    actions = [str(a) for a in finding.get("recommended_actions") or [] if str(a).strip()][:3]
    if actions:
        fields.append((t("建议", "Recommendation"), "；".join(actions)))
    subject = _defang_links(subject, base_url)
    fields = [(label, _defang_links(value, base_url)) for label, value in fields]
    return Payload(
        kind="finding",
        subject=subject,
        heading=t(f"AI 调查结论 · {subject}", f"AI finding · {subject}"),
        severity=severity,
        fields=tuple(fields),
        untrusted=True,
        link=_link(base_url, "/v2/analysis"),
    )


def sample() -> Payload:
    t = output_lang.t
    return Payload(
        kind="test", subject=t("测试通知", "Test notification"),
        heading=t("测试通知", "Test notification"), severity="info",
        fields=((t("说明", "Note"),
                 t(f"这是一条来自 {APP_NAME} 的测试消息，收到即链路正常。",
                   f"This is a test message from {APP_NAME}. If you received it, delivery works.")),),
    )
