---
id: firewall_sessions_near_limit
alerts: [NetworkFirewallSessionsNearLimit]
title_zh: 防火墙会话数接近上限
title_en: Firewall session table near capacity
tags: [firewall, sessions, capacity]
---

# 防火墙会话数接近上限

## 触发条件
`network:firewall_sessions:current / network:firewall_session_capacity:max > 0.8` 持续 10 分钟。
会话数来自各厂商私有 MIB（华为 hwSecStatMonTotalSess、H3C hh3cSessionStatCount、Cisco ASA cfwConnectionStatValue、Juniper SRX jnxJsSPUMonitoringCurrentFlowSession、FortiGate fgSysSesCount、Palo Alto panSessionActive、Check Point fwNumConn 等）。容量只用台账配置的 `rst_firewall_session_capacity`（决策 D2）；没有配置容量的防火墙不报这条告警，会话数趋势照常可查。设备自报的上限（SRX `jnxJsSPUMonitoringMaxFlowSession`、Palo Alto `panSessionMax`、山石 `hillstoneSysSessionMax`、深信服 `sfSessionMax`、Check Point `fwConnTableLimit`）可以作为台账填写容量时的参考。

## 影响
会话表满后新建连接被丢弃，表现为部分用户/应用连不上，而已有连接正常，容易被误判为应用故障。

## 排查步骤
1. 是突增还是逐步增长：
   `network:firewall_sessions:current{instance="<防火墙>"}` 看 24 小时和 7 天；对比 `offset 7d`。
2. 新建速率是否异常（突增通常是扫描/攻击或应用异常重连）：
   - FortiGate：`fgSysSesRate1`
   - 华为：没有可轮询的新建速率对象，看 `rate` 不适用，改看 `hwSecStatMonUdpSess / hwSecStatMonTotalSess`（UDP 占比突增常见于 UDP Flood）
   - H3C：没有核实过的新建速率 OID，登录设备 `display session statistics` 查看
3. 登录看会话按源/目的/应用分布：
   - 华为 USG：`display firewall session table verbose`、`display firewall statistics system`
   - H3C SecPath：`display session table`、`display session statistics`
   - Cisco ASA：`show conn count`、`show local-host | include host|count/limit`（找连接数最多的主机）
   - FortiGate：`diagnose sys session stat`、`diagnose sys session filter src <IP>` + `diagnose sys session list`
   - Juniper SRX：`show security flow session summary`、`show security flow session source-prefix <IP>`
   - Palo Alto：`show session info`、`show session all filter source <IP>`
4. 单个源 IP 占用大量会话 → 中毒主机/扫描器/异常应用；大量半开连接 → SYN Flood；大量 UDP 短会话 → DNS/NTP 类业务老化时间过长。
5. 长期增长：用 `predict_linear(network:firewall_sessions:current{instance="<防火墙>"}[7d], 30 * 86400)` 估算 30 天后的会话数。

## 处置
- 异常源：按源 IP 限制会话数（华为/H3C 会话限制策略、FortiGate per-IP shaper/DoS policy、ASA `set connection per-client-max`），隔离中毒主机。
- 攻击：开启 SYN Cookie / DoS 防护。
- 老化时间过长：缩短 UDP/DNS 等短连接业务的会话老化时间。
- 容量不足：扩容或升级型号；更新台账中的容量值。

## 恢复确认
会话使用率回到 70% 以下，新建速率恢复基线。

---

# Firewall session table near capacity

## Trigger
Unified sessions / capacity > 80% for 10 minutes. Capacity comes only from the inventory value `rst_firewall_session_capacity` (decision D2); firewalls without it do not alert. Device-reported maxima are a reference for filling in the inventory.

## Impact
When the table is full new connections are dropped while existing ones keep working, which is often mistaken for an application fault.

## Steps
1. Spike or trend: compare 24h/7d and `offset 7d`.
2. New-session rate (FortiGate fgSysSesRate1; no pollable object on Huawei/H3C, check on the device): spikes indicate scans, attacks or reconnect storms.
3. Top talkers: Huawei `display firewall session table verbose`; H3C `display session statistics`; ASA `show conn count`, `show local-host`; FortiGate `diagnose sys session stat` / filter by source; SRX `show security flow session summary`; Palo Alto `show session info`.
4. One source with many sessions = infected host/scanner; many half-open = SYN flood; many short UDP = timeouts too long.
5. Forecast with `predict_linear(...[7d], 30*86400)`.

## Remediation
Per-source session limits and host isolation; SYN cookies / DoS policy; shorter UDP/DNS timeouts; capacity upgrade and update the inventory capacity.

## Verify
Usage below 70% and new-session rate at baseline.
