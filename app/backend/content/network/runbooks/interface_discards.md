---
id: interface_discards
alerts: [NetworkInterfaceDiscardRateHigh]
title_zh: 接口丢包率过高
title_en: High interface discard rate
tags: [interface, discards, congestion, qos]
---

# 接口丢包率过高

## 触发条件
丢弃包 / 总包 > 1% 且丢弃速率 > 10 pps，持续 10 分钟。台账把接口标为「忽略」（`rst_interface_policy{policy="ignore"}`）时不报，与接口 down、抖动、带宽、错包、丢包一致（决策 D10）。

## 原理
Discard 是「包没有错，但设备主动丢了」。出向丢包最常见的原因是拥塞：出口队列满（持续高利用率或微突发，比如多个 10G 口汇聚到一个 10G 上行）。入向丢包多为策略丢弃：未知 VLAN、ACL/流策略、QoS 限速、CPU 保护（CPP/CoPP）、入向缓冲不足。

## 排查步骤
1. 看同一接口的利用率：
   `rate(ifHCOutOctets{instance="<设备>", ifName="<接口>"}[5m]) * 8 / (ifHighSpeed{instance="<设备>", ifName="<接口>"} * 1e6)`
   利用率高 + 出向丢包 → 拥塞，按带宽手册处理。
   利用率不高（< 50%）+ 出向丢包 → 微突发：5 分钟平均看不出秒级打满，需要设备上的队列统计。
2. 看队列统计：
   - 华为：`display qos queue statistics interface <接口>`，看哪个队列 `Discarded`
   - H3C：`display qos queue-statistics interface <接口> outbound`
   - Cisco：`show policy-map interface <接口>`、`show queueing interface <接口>`（Catalyst `show platform hardware fed switch active qos queue stats interface <接口>`）
   - Juniper：`show interfaces queue <接口>`
3. 入向丢包：
   - 未知 VLAN / 不允许的 VLAN：检查对端 Trunk 允许的 VLAN 与本端是否一致。
   - ACL / 流策略：华为 `display traffic policy statistics interface <接口> inbound`，Cisco `show access-lists` 看命中计数。
   - 广播风暴触发风暴抑制：`rate(ifHCInBroadcastPkts{instance="<设备>", ifName="<接口>"}[5m])`。
4. 确认丢的是什么业务：语音/视频对丢包敏感，查是否被分到了正确的优先级队列。

## 处置
- 拥塞：扩容或分流；对关键业务配置优先级队列，对大流量业务配置整形。
- 微突发：调大出口缓冲（Cisco Catalyst 9000 `qos queue-softmax-multiplier 1200`；华为/H3C 的端口缓冲命令随型号不同，以该型号配置手册为准），或把汇聚上行升速。
- 策略丢弃：修正 VLAN 允许列表、ACL 或限速配置。

## 恢复确认
丢包率低于 0.1%，业务侧（如语音 MOS、应用超时）恢复。

---

# High interface discard rate

## Trigger
Discards / total packets > 1% and > 10 discards/s for 10 minutes. Interfaces the inventory marks as ignore (`rst_interface_policy{policy="ignore"}`) never raise this alert, consistent with all other interface alerts (decision D10).

## Background
Discards are healthy packets the device chose to drop. Outbound: congestion, either sustained utilization or microbursts (several 10G ports fanning into one 10G uplink). Inbound: policy drops (unknown VLAN, ACL, policing, control-plane protection) or ingress buffer shortage.

## Steps
1. Check utilization of the same port. High utilization + discards = congestion (see the bandwidth runbook). Low average utilization + discards = microbursts invisible at 5m resolution.
2. Queue stats: Huawei `display qos queue statistics interface <if>`, H3C `display qos queue-statistics interface <if> outbound`, Cisco `show policy-map interface <if>` / `show platform hardware fed ... qos queue stats`, Juniper `show interfaces queue <if>`.
3. Inbound: compare allowed VLANs on both trunk ends, check ACL/traffic-policy hit counters, check broadcast rate for storm control.
4. Confirm which traffic class is being dropped; voice/video must be in priority queues.

## Remediation
Add capacity or split traffic, prioritize critical classes and shape bulk traffic; tune buffers for microbursts or upgrade the uplink; fix VLAN lists, ACLs or policers.

## Verify
Discard ratio below 0.1% and application symptoms gone.
