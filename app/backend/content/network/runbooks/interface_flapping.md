---
id: interface_flapping
alerts: [NetworkInterfaceFlapping]
title_zh: 链路抖动
title_en: Interface flapping
tags: [interface, link, flapping]
---

# 链路抖动

## 触发条件
`changes(ifOperStatus[10m]) > 3`：10 分钟内接口状态变化超过 3 次（至少两次 down/up）。注意采集间隔内的快速抖动看不到，实际抖动次数通常更多。台账把接口标为「忽略」（`rst_interface_policy{policy="ignore"}`）时不报，与接口 down、抖动、带宽、错包、丢包一致（决策 D10）。

## 影响
抖动比彻底 down 更伤：每次 up/down 都会触发 STP 拓扑变化、OSPF/BGP 邻居重建、MAC 表刷新，可能波及整个二层域。

## 排查步骤
1. 确认范围：同一设备多口同时抖还是单口？
   `changes(ifOperStatus{instance="<设备>"}[10m]) > 0`
   多口同时抖：查设备 CPU（`network:device_cpu_usage:max_percent`）、单板、电源；单口抖：按物理链路查。
2. 用 ifLastChange 补足采集间隔里看不到的变化：`changes(ifLastChange{instance="<设备>", ifName="<接口>"}[1h])`。
3. 看错包是否同时增长（物理层劣化的典型表现）：`rate(ifInErrors{instance="<设备>", ifName="<接口>"}[5m])`。有错包 → 按错包手册查光功率/线缆。
4. 设备日志中查 down/up 的原因：
   - 华为：`display logbuffer | include <接口>`，关注 `IFNET/2/linkDown_active`、`PHY` 相关日志；`display interface <接口>` 里的 `Physical up/down` 统计次数
   - H3C：`display logbuffer | include <接口>`，关注 `IFNET/3/PHY_UPDOWN`
   - Cisco：`show logging | include <接口>`，关注 `%LINK-3-UPDOWN`、`%LINEPROTO-5-UPDOWN`；`show interface <接口>` 看 `carrier transitions`
   - Juniper：`show log messages | match "SNMP_TRAP_LINK"`
5. 常见原因与判断：
   - 光功率临界（RX 接近下限）：`display transceiver ...` 看 RX，偏低就清洁或换跳线/光模块。
   - 自协商问题：两端一端强制、一端自协商，固定两端速率双工。
   - 对端设备重启或端口被环路保护（loop-detection / BPDU guard / port-security）反复 err-disable：查对端日志。
   - 运营商线路不稳：专线口抖动且两端光功率正常，联系运营商查传输。
6. 抖动期间如果频繁触发路由收敛，考虑临时 `shutdown` 该口（有冗余链路时），并配置抑制：华为 `port link-flap trigger error-down`、Cisco `link-flap` errdisable 检测、Juniper `hold-time up/down`。

## 恢复确认
`changes(ifOperStatus{instance="<设备>", ifName="<接口>"}[30m]) == 0`，错包不再增长。

---

# Interface flapping

## Trigger
`changes(ifOperStatus[10m]) > 3`. Flaps faster than the scrape interval are invisible, so the real count is usually higher. Interfaces the inventory marks as ignore (`rst_interface_policy{policy="ignore"}`) never raise this alert, consistent with all other interface alerts (decision D10).

## Impact
Each transition triggers STP topology changes, OSPF/BGP re-adjacency and MAC flushes; worse than a clean outage.

## Steps
1. Many ports on one device flapping = check device CPU, line card, PSU. One port = physical link.
2. Use `changes(ifLastChange[1h])` to catch flaps between scrapes.
3. Check `rate(ifInErrors[5m])` on the same port; rising errors point to a degrading optic/cable.
4. Device logs: Huawei/H3C `display logbuffer | include <if>`; Cisco `show logging | include <if>` and `carrier transitions` in `show interface`; Juniper `show log messages | match SNMP_TRAP_LINK`.
5. Usual causes: marginal RX power (clean/replace optics), auto-negotiation mismatch (hard-set both ends), far-end reboot or loop/BPDU guard err-disable cycles, carrier circuit instability.
6. If it destabilizes routing and redundancy exists, shut the port temporarily and configure flap dampening (Huawei `port link-flap trigger error-down`, Cisco link-flap errdisable, Juniper `hold-time`).

## Verify
No state changes for 30 minutes and no error growth.
