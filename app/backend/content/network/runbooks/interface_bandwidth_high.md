---
id: interface_bandwidth_high
alerts: [NetworkInterfaceBandwidthHigh, NetworkInterfaceBandwidthCritical]
title_zh: 接口带宽利用率过高
title_en: High interface bandwidth utilization
tags: [interface, bandwidth, capacity, congestion]
---

# 接口带宽利用率过高

## 触发条件
`rate(ifHCInOctets[5m]) * 8 / (ifHighSpeed * 1e6)`（或出向）超过 80% 持续 10 分钟（warning），超过 95% 持续 5 分钟（critical）。label `direction` 表示方向。台账把接口标为「忽略」（`rst_interface_policy{policy="ignore"}`）时不报，与接口 down、抖动、带宽、错包、丢包一致（决策 D10）。

## 排查步骤
1. 确认是突发还是趋势：看过去 24 小时和 7 天同时刻：
   `rate(ifHCInOctets{instance="<设备>", ifName="<接口>"}[5m]) * 8`
   `rate(ifHCInOctets{instance="<设备>", ifName="<接口>"}[5m] offset 7d) * 8`
   每天同一时段都高 → 容量不足；只有今天高 → 突发流量（备份、版本分发、攻击）。
2. 判断是否已经丢包：`rate(ifOutDiscards{instance="<设备>", ifName="<接口>"}[5m])`。出向 95% 以上并伴随出向丢包，业务已经受影响。
3. 如果是聚合口，看成员口是否负载不均（哈希不均会导致单成员打满而聚合口总利用率不高）：
   `rate(ifHCOutOctets{instance="<设备>", ifAlias=~".*<聚合口描述>.*"}[5m]) * 8 / (ifHighSpeed * 1e6 > 0)`
   华为 `display eth-trunk <id>`、H3C `display link-aggregation verbose`、Cisco `show etherchannel load-balance`。
4. 找流量来源：SNMP 只能看到接口总量，具体五元组需要 NetStream/sFlow/NetFlow：
   - 华为：`display netstream cache` 或在 NetStream 分析平台看 Top Talker
   - H3C：`display ip netstream cache`
   - Cisco：`show flow monitor <名称> cache sort highest counter bytes top 10`
   没有流量分析时，看下游哪个接口的入向同时升高来定位来源：
   `topk(10, rate(ifHCInOctets{instance=~"<下游设备>"}[5m]) * 8)`
5. 冗余链路是否都在工作：等价路由/主备链路中有一条 down 会让另一条翻倍，查 `ifOperStatus` 和路由表。

## 处置
- 突发：联系业务方调整（备份限速、错峰），必要时在边界设备上做 QoS 限速。
- 负载不均：调整聚合哈希算法（源目 IP + 端口）。
- 冗余链路 down：恢复故障链路。
- 长期趋势：用 `predict_linear(rate(ifHCInOctets[1h])[7d:1h], 30*86400)` 估算何时到 100%，提扩容申请（升速率或增加聚合成员）。

## 恢复确认
利用率回到 70% 以下且无出向丢包。

---

# High interface bandwidth utilization

## Trigger
In/out utilization above 80% for 10m (warning) or 95% for 5m (critical); the `direction` label tells which. Interfaces the inventory marks as ignore (`rst_interface_policy{policy="ignore"}`) never raise this alert, consistent with all other interface alerts (decision D10).

## Steps
1. Burst or trend: compare with `offset 1d` / `offset 7d`. High every day at the same time = capacity; only today = burst (backup, software distribution, attack).
2. Check whether it is already dropping: `rate(ifOutDiscards[5m])`.
3. For LAGs, check member balance; one saturated member hides behind a moderate LAG average. Huawei `display eth-trunk`, H3C `display link-aggregation verbose`, Cisco `show etherchannel load-balance`.
4. Find the source with NetStream/NetFlow/sFlow (Huawei `display netstream cache`, Cisco `show flow monitor ... cache sort highest counter bytes top 10`). Without flow data, find which downstream interface's inbound rose at the same time.
5. Check whether a redundant/ECMP link is down, doubling the load on this one.

## Remediation
Throttle or reschedule bursts, QoS at the edge; fix LAG hashing (src/dst IP + port); restore the failed redundant link; for trends, forecast with `predict_linear` and request an upgrade.

## Verify
Utilization below 70% and no outbound discards.
