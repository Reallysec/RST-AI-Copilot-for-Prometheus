# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Markdown for the network-operations report. Pure functions, no I/O."""

from __future__ import annotations

from . import output_lang, report_agg
from .product import APP_NAME

_BLOCKS = "▁▂▃▄▅▆▇█"


def sparkline(counts: list[int]) -> str:
    if not counts:
        return ""
    hi = max(counts)
    if hi <= 0:
        return _BLOCKS[0] * len(counts)
    return "".join(_BLOCKS[max(0, min(int(round(c / hi * (len(_BLOCKS) - 1))), len(_BLOCKS) - 1))]
                   for c in counts)


def pct(v: float | None, digits: int = 1) -> str:
    return "—" if v is None else f"{v * 100:.{digits}f}%"


def _t(zh: str, en: str) -> str:
    return output_lang.t(zh, en)


def _kpi(label: str, value) -> str:
    return f"- **{label}**{_t('：', ': ')}{value}"


def _cell(v) -> str:
    return str(v if v not in (None, "") else "—").replace("|", "\\|")


def _iface(r: dict) -> str:
    return f"`{_cell(r.get('instance'))}` {_cell(r.get('ifName'))}"


def _head(title: str, src: dict) -> list[str]:
    """Section heading, plus a loud marker when its numbers are placeholders."""
    lines = [title, ""]
    reason = (src or {}).get("degraded")
    if reason:
        lines += [_t(f"> ⚠️ 本节数据获取失败，下方内容**不代表真实情况**：{reason}",
                     f"> ⚠️ Data for this section could not be fetched; what follows "
                     f"**does not reflect reality**: {reason}"), ""]
    return lines


def _none(lines: list[str], zh: str, en: str) -> list[str]:
    return lines + [f"_{_t(zh, en)}_", ""]


def _section_summary(ctx: dict) -> list[str]:
    a, av, ln, cap, f = ctx["alerts"], ctx["availability"], ctx["links"], ctx["capacity"], ctx["findings"]
    now = a.get("firing_now")
    peak = ln["links"][0] if ln["links"] else None
    return [
        _t("## 一、摘要", "## 1. Summary"), "",
        _kpi(_t("告警触发", "Alerts fired"),
             _t(f"{a['total']}（严重 {a['severity']['critical']} · 警告 {a['severity']['warning']}）",
                f"{a['total']} (critical {a['severity']['critical']} · warning {a['severity']['warning']})")),
        _kpi(_t("当前未恢复", "Still firing"),
             "—" if now is None else _t(f"严重 {now['critical']} · 警告 {now['warning']}",
                                        f"critical {now['critical']} · warning {now['warning']}")),
        _kpi(_t("设备可达率（ICMP）", "Device reachability (ICMP)"), pct(av["avg_reachability"], 2)),
        _kpi(_t("SNMP 采集成功率", "SNMP collection success"), pct(av["avg_snmp"], 2)),
        _kpi(_t("最高链路峰值利用率", "Highest link peak utilization"),
             f"{pct(peak['peak'])} · {_iface(peak)}" if peak else "—"),
        _kpi(_t("容量风险", "Capacity risks"),
             _t("—（容量预测是企业版功能）", "— (forecast is an Enterprise feature)") if capacity_risks(cap) is None
             else capacity_risks(cap)),
        _kpi(_t("AI 调查/分诊", "AI investigations / triage"), f["total"]),
        "",
    ]


def _section_alerts(ctx: dict) -> list[str]:
    a = ctx["alerts"]
    lines = _head(_t("## 二、告警概况", "## 2. Alert overview"), a)
    if a["degraded"]:
        return lines
    if a["total"] == 0:
        return _none(lines, "本周期没有告警触发。", "No alerts fired in this period.")
    spark = sparkline([p["count"] for p in a["timeline"]])
    if spark:
        lines += [_kpi(_t("触发曲线", "Firing curve"), f"`{spark}`"), ""]
    lines += [_t("| 告警 | 次数 | 严重度 |", "| Alert | Count | Severity |"), "|---|---:|---|"]
    lines += [f"| {_cell(r['alertname'])} | {r['count']} | {r['severity']} |" for r in a["top_alerts"]]
    lines.append("")
    if a["top_devices"]:
        lines += [_t("| 设备 | 告警数 |", "| Device | Alerts |"), "|---|---:|"]
        lines += [f"| `{_cell(r['instance'])}` | {r['count']} |" for r in a["top_devices"]]
        lines.append("")
    return lines


def _section_links(ctx: dict) -> list[str]:
    ln = ctx["links"]
    lines = _head(_t("## 三、TOP 利用率链路", "## 3. Top link utilization"), ln)
    if ln["degraded"]:
        return lines
    if not ln["links"]:
        return _none(lines, "没有接口流量数据。", "No interface traffic data.")
    lines += [_t("| 设备 / 接口 | 描述 | 峰值 | 平均 |", "| Device / interface | Description | Peak | Average |"),
              "|---|---|---:|---:|"]
    lines += [f"| {_iface(r)} | {_cell(r['ifAlias'])} | {pct(r['peak'])} | {pct(r['avg'])} |" for r in ln["links"]]
    return lines + [""]


def _section_errors(ctx: dict) -> list[str]:
    e = ctx["errors"]
    lines = _head(_t("## 四、错包 / 丢包", "## 4. Errors / discards"), e)
    if e["degraded"]:
        return lines
    for key, zh, en in (("errors", "错包", "Error packets"), ("discards", "丢包", "Discarded packets")):
        lines += [f"**{_t(zh, en)}**", ""]
        if not e[key]:
            lines += [_t("_本周期为零。_", "_None in this period._"), ""]
            continue
        lines += [_t("| 设备 / 接口 | 描述 | 包数 |", "| Device / interface | Description | Packets |"), "|---|---|---:|"]
        lines += [f"| {_iface(r)} | {_cell(r['ifAlias'])} | {r['count']:,} |" for r in e[key]]
        lines.append("")
    return lines


def _section_availability(ctx: dict) -> list[str]:
    av = ctx["availability"]
    lines = _head(_t("## 五、设备可用率", "## 5. Device availability"), av)
    if av["degraded"]:
        return lines
    if not av["devices"]:
        return _none(lines, "没有设备采集数据。", "No device collection data.")
    lines += [_kpi(_t("设备数", "Devices"), av["devices"]),
              _kpi(_t("平均可达率（ICMP）", "Average reachability (ICMP)"), pct(av["avg_reachability"], 2)),
              _kpi(_t("平均 SNMP 采集成功率", "Average SNMP collection success"), pct(av["avg_snmp"], 2)), ""]
    if av["worst"]:
        lines += [_t("| 设备 | 可达率 | SNMP 采集 |", "| Device | Reachability | SNMP collection |"), "|---|---:|---:|"]
        lines += [f"| `{_cell(r['instance'])}` | {pct(r['reachability'], 2)} | {pct(r['snmp'], 2)} |"
                  for r in av["worst"]]
        lines.append("")
    return lines


def capacity_risks(c: dict) -> int | None:
    """Rows expected to reach their threshold within the horizon; None without the forecast."""
    if c.get("method") != "forecast":
        return None
    rows = (c.get("links") or []) + (c.get("firewalls") or []) + (c.get("devices") or [])
    return sum(1 for r in rows if r.get("days_to_threshold") is not None)


def _section_capacity(ctx: dict) -> list[str]:
    c = ctx["capacity"]
    lines = _head(_t("## 六、容量风险", "## 6. Capacity risk"), c)
    if c["degraded"]:
        return lines
    forecast = c.get("method") == "forecast"
    days, fit = c.get("horizon_days", 7), c.get("fit_window_days") or 0
    if forecast:
        lines += [_t(f"按本报表周期（近 {fit:g} 天）拟合趋势，外推 {days} 天，将到达阈值的对象排在前面；"
                     f"历史数据不足拟合窗口的对象不出预测，标为「数据不足」。",
                     f"Trend fitted over this report's period (last {fit:g} d) and extrapolated {days} d; "
                     f"objects reaching their threshold come first. Objects with less history than the fit "
                     f"window get no forecast and read 'insufficient data'."), ""]
    else:
        lines += [_t("当前利用率排行。", "Current utilization ranking."), ""]
    if c.get("needs_license"):
        lines += [_t("> 容量预测是企业版功能。", "> Capacity forecasting is an Enterprise feature."), ""]
    devices = c.get("devices") or []
    if not c["links"] and not c["firewalls"] and not devices:
        return _none(lines, "没有可展示的数据。", "Nothing to show.")

    def eta(r: dict) -> str:
        d = r.get("days_to_threshold")
        return "—" if d is None else _t(f"{d} 天", f"{d} d")

    def predicted(r: dict) -> str:
        return _t("数据不足", "insufficient data") if r.get("insufficient") else pct(r.get("predicted"))

    if c["links"] and forecast:
        lines += [_t("| 设备 / 接口 | 描述 | 当前 | 预测 | 预计到达 |",
                     "| Device / interface | Description | Now | Predicted | ETA |"),
                  "|---|---|---:|---:|---:|"]
        lines += [f"| {_iface(r)} | {_cell(r['ifAlias'])} | {pct(r['current'])} | {predicted(r)} | {eta(r)} |"
                  for r in c["links"]]
        lines.append("")
    elif c["links"]:
        lines += [_t("| 设备 / 接口 | 描述 | 当前利用率 |", "| Device / interface | Description | Utilization |"),
                  "|---|---|---:|"]
        lines += [f"| {_iface(r)} | {_cell(r['ifAlias'])} | {pct(r['current'])} |" for r in c["links"]]
        lines.append("")
    if c["firewalls"] and forecast:
        lines += [_t("| 防火墙 | 会话占用 | 预测 | 预计到达 |", "| Firewall | Session usage | Predicted | ETA |"),
                  "|---|---:|---:|---:|"]
        lines += [f"| `{_cell(r['instance'])}` | {pct(r['current'])} | {predicted(r)} | {eta(r)} |"
                  for r in c["firewalls"]]
        lines.append("")
    elif c["firewalls"]:
        lines += [_t("| 防火墙 | 会话占用 |", "| Firewall | Session usage |"), "|---|---:|"]
        lines += [f"| `{_cell(r['instance'])}` | {pct(r['current'])} |" for r in c["firewalls"]]
        lines.append("")
    if devices:
        kinds = {"cpu": ("CPU %", "CPU %"), "memory": ("内存 %", "Memory %"), "temperature": ("温度 °C", "Temp °C")}
        lines += [_t("| 设备 | 指标 | 当前 | 阈值 | 预计到达 |", "| Device | Metric | Now | Threshold | ETA |"),
                  "|---|---|---:|---:|---:|"]
        lines += [f"| `{_cell(r['instance'])}` | {_t(*kinds.get(r['kind'], (r['kind'], r['kind'])))} | "
                  f"{r['current']} | {r['threshold']:g} | {eta(r)} |" for r in devices]
        lines.append("")
    return lines


def _section_findings(ctx: dict) -> list[str]:
    f = ctx["findings"]
    lines = _head(_t("## 七、AI 调查结论摘要", "## 7. AI findings"), f)
    if f["degraded"]:
        return lines
    if not f["items"]:
        return _none(lines, "本周期没有 AI 调查或分诊记录。", "No AI investigation or triage records in this period.")
    for r in f["items"]:
        sev = f" · {r['severity']}" if r["severity"] else ""
        lines.append(f"- **{_cell(r['title'])}**{sev}{_t('：', ': ')}{_cell(r['summary'])[:200]}")
    return lines + [""]


TITLES = {"daily": ("网络运维日报", "Network operations daily report"),
          "weekly": ("网络运维周报", "Network operations weekly report"),
          "monthly": ("网络运维月报", "Network operations monthly report")}


def assemble_markdown(ctx: dict) -> str:
    title = _t(*TITLES.get(ctx.get("period", ""), TITLES["daily"]))
    md: list[str] = [
        f"# {title} · {ctx['label']}", "",
        _kpi(_t("生成时间", "Generated at"), ctx["generated_at"]),
        _kpi(_t("区间", "Range"), f"{ctx['start_at']} → {ctx['end_at']}"),
        "",
    ]
    degraded = report_agg.collect_degraded(ctx)
    if degraded:
        # Up top: a reader who stops after the summary must still see it.
        md += [_t("> ⚠️ **本报告数据不完整。** 以下数据源获取失败：",
                  "> ⚠️ **This report is incomplete.** These sources could not be fetched:"), ""]
        md += [f">   - {d['label']}{_t('：', ': ')}{d['reason']}" for d in degraded]
        md += [""]
    for section in (_section_summary, _section_alerts, _section_links, _section_errors,
                    _section_availability, _section_capacity, _section_findings):
        md += section(ctx)
    md += ["---", _t(f"_由 {APP_NAME} 自动生成，分发前请人工复核。_",
                     f"_Generated by {APP_NAME}. Review before distributing._")]
    return "\n".join(md)
