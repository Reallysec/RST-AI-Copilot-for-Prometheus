---
id: device_cpu_high
alerts: [NetworkDeviceCpuHigh]
title_zh: 设备 CPU 利用率过高
title_en: High device CPU
tags: [device, cpu, control-plane]
---

# 设备 CPU 利用率过高

## 触发条件
`network:device_cpu_usage:max_percent > 85` 持续 10 分钟。该记录规则取每台设备最高的单板/引擎 CPU（华为 hwEntityCpuUsage、H3C hh3cEntityExtCpuUsage、Cisco cpmCPUTotal5minRev、Juniper RE jnxOperatingCPU、FortiGate fgSysCpuUsage 等，无私有 MIB 时用 hrProcessorLoad）。

## 原理
交换机/路由器的转发由芯片完成，CPU 高影响的是控制面：路由协议、STP、ARP、SNMP、SSH。CPU 长期打满会导致协议邻居超时、管理登录卡顿、SNMP 采集超时。防火墙的 CPU 则直接关系到转发和安全检测性能。

## 排查步骤
1. 看是哪块板/哪个引擎：
   - 华为：`hwEntityCpuUsage{instance="<设备>"}`（按 entPhysicalName 区分主控/业务板）
   - H3C：`hh3cEntityExtCpuUsage{instance="<设备>"}`
   - Cisco：`cpmCPUTotal5minRev{instance="<设备>"}`
2. 看开始时间并关联：同一时间是否有链路抖动（`changes(ifOperStatus{instance="<设备>"}[30m])`）、广播激增（`rate(ifHCInBroadcastPkts{instance="<设备>"}[5m])`）、配置变更。
3. 登录查占用 CPU 的进程/任务：
   - 华为：`display cpu-usage`（看 Top 任务，如 `SOCK`、`ARP`、`FTS`、`BGP`）、`display cpu-defend statistics`（上送 CPU 的报文）
   - H3C：`display cpu-usage`、`display process cpu`
   - Cisco IOS/IOS-XE：`show processes cpu sorted 5min`、`show processes cpu history`；`show platform software fed switch active punt cpuq brief`（上送 CPU 的报文）
   - Juniper：`show system processes extensive`、`show chassis routing-engine`
   - FortiGate：`get system performance status`、`diagnose sys top 5 20`
4. 常见原因：
   - 环路/广播风暴：大量广播/ARP 上送 → 查 STP 拓扑变化、开环路检测；
   - ARP 扫描 / 大量未知目的流量上送；
   - 路由震荡：BGP/OSPF 反复收敛（看邻居日志）；
   - SNMP 采集过于频繁或一次 walk 过大的表（`snmp_scrape_duration_seconds` 很高）→ 降低采集频率或拆模块；
   - 防火墙：新建会话速率突增（攻击/扫描）、开启了大量 IPS/AV 检测。
5. CPU 高时 SNMP 本身可能超时，指标出现断点，这本身就是旁证。

## 处置
- 风暴/环路：找到环路端口并 shutdown，开启风暴抑制和环路检测。
- 上送攻击：在 CPU 防护策略（华为 cpu-defend、Cisco CoPP）中对异常源限速。
- SNMP 负载：把采集间隔从 30s 调到 60s，或减少 walk 的表。
- 软件缺陷：对照厂商 bug 库，计划升级。

## 恢复确认
CPU 回到 60% 以下持续 30 分钟，协议邻居稳定。

---

# High device CPU

## Trigger
`network:device_cpu_usage:max_percent > 85` for 10 minutes (highest board/engine CPU per device across vendors, HOST-RESOURCES as fallback).

## Background
On switches/routers forwarding is in hardware; high CPU hurts the control plane (routing protocols, STP, ARP, SNMP, SSH). On firewalls it directly limits throughput and inspection.

## Steps
1. Identify the board/engine from the raw vendor metric.
2. Correlate the start time with flaps, broadcast spikes and config changes.
3. Top processes: Huawei `display cpu-usage`, `display cpu-defend statistics`; H3C `display process cpu`; Cisco `show processes cpu sorted 5min` and punt queue stats; Juniper `show system processes extensive`; FortiGate `get system performance status`, `diagnose sys top`.
4. Usual causes: loops/broadcast storms, ARP scans, routing churn, heavy SNMP walks, firewall new-session floods or heavy inspection.
5. Gaps in SNMP data during the event are themselves a symptom.

## Remediation
Break loops and enable storm control; rate-limit abusive punts via cpu-defend/CoPP; lighten SNMP polling; plan upgrades for known bugs.

## Verify
CPU below 60% for 30 minutes with stable adjacencies.
