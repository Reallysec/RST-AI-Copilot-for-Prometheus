---
id: interface_down
alerts: [NetworkInterfaceDown]
title_zh: 接口中断（管理 up、运行 down）
title_en: Interface down (admin up, oper down)
tags: [interface, link, physical]
---

# 接口中断

## 触发条件
接口 `ifAdminStatus == 1` 而 `ifOperStatus` 为 2（down）或 7（lowerLayerDown），持续 2 分钟。默认只报有描述（ifAlias 非空）的接口；台账可以用 `rst_interface_policy` 覆盖：标为 critical 的接口没有描述也报，标为 ignore 的接口不报（决策 D1），且该接口的抖动、带宽、错包、丢包告警也全部不报（决策 D10）。
某个接口不该报却报了、或该报没报：先查台账里该接口的策略 `rst_interface_policy{instance="<设备>", ifIndex="<索引>"}`，再查 ifAlias 是否为空。

## 先判断影响范围
1. 看这是不是单条链路：同一设备同一时间还有多少接口 down？
   `count by (instance) ((ifOperStatus == 2 or ifOperStatus == 7) and on(instance, ifIndex) ifAdminStatus == 1)`
   一台设备大量接口同时 down，多半是单板/电源/整机问题，转查板卡和 `NetworkDevicePowerSupplyFailure`。
2. 看对端：ifAlias 通常写了对端设备和端口（如 `to-core1-GE1/0/24`）。在对端设备上查同一条链路的状态；两端都 down 是线路或光模块问题，只有一端 down 多为本端端口或配置问题。
3. 有冗余吗：如果是 Eth-Trunk/Port-channel 成员口，查聚合口是否还 up、带宽是否够：
   `rate(ifHCOutOctets{instance="<设备>", ifName=~"Eth-Trunk.*|Port-channel.*|Bridge-Aggregation.*"}[5m]) * 8`

## 排查步骤
1. 确认 down 的时间点：`ifOperStatus{instance="<设备>", ifName="<接口>"}` 看最近 1 小时曲线；`changes(ifOperStatus{...}[1h])` 大于 2 说明是在抖动，转看抖动手册。
2. 登录设备看接口和日志：
   - 华为：`display interface <接口>`（看 `current state`、`Line protocol`、`Last physical down time`），`display logbuffer | include <接口>`
   - H3C：`display interface <接口>`，`display logbuffer | include <接口>`
   - Cisco：`show interface <接口>`，`show logging | include <接口>`
   - Juniper：`show interfaces <接口> extensive`，`show log messages | match <接口>`
   - 锐捷：`show interface <接口>`，`show logging`
3. 光口查光功率：
   - 华为：`display transceiver interface <接口> verbose`（看 RX Power 是否低于下限，常见 < -14 dBm）
   - H3C：`display transceiver diagnosis interface <接口>`
   - Cisco：`show interfaces <接口> transceiver detail`
   - Juniper：`show interfaces diagnostics optics <接口>`
   RX 很低或无光：查光纤、跳线、对端是否发光；RX 正常但仍 down：查两端速率/双工/FEC 是否一致、光模块型号是否匹配（单模/多模、波长）。
   回看 down 之前：`network:transceiver_rx_power:dbm{instance="<设备>", port="<接口>"} > -30` 看近几小时曲线（≤ -30 dBm 是无光读数，要排除），`rate(ifInErrors{instance="<设备>", ifName="<接口>"}[5m])` 看错包是否先涨。收光在 down 之前就持续下降、错包随之上涨，是光模块或光纤在慢慢劣化（接头脏污、老化、弯折受压），换跳线 / 清洁端面 / 换模块，而不只是重启端口。
4. 电口：查网线、对端设备是否掉电；`display interface` 中的协商结果是否一致。
5. 状态是 lowerLayerDown（7）：通常是聚合口的所有成员都 down，或子接口所属物理口 down，去查下层接口。
6. 如果是计划内操作（割接、对端设备维护）：在 Copilot 里给该接口建静默，并补上 ifAlias 说明。

## 处置
- 线路/光模块故障：更换跳线或光模块，联系运营商（专线）。
- 端口故障：迁移到备用端口，更新 ifAlias。
- 长期废弃的接口：在设备上 `shutdown`（ifAdminStatus 变 2 后不再告警），或清掉 ifAlias。

## 恢复确认
`ifOperStatus{instance="<设备>", ifName="<接口>"} == 1` 且 10 分钟内 `changes(...)` 为 0；检查该口错包 `rate(ifInErrors[5m])` 没有增长。

---

# Interface down

## Trigger
`ifAdminStatus == 1` while `ifOperStatus` is 2 (down) or 7 (lowerLayerDown) for 2 minutes. By default only interfaces with a description (non-empty ifAlias) alert; the inventory can override per interface with `rst_interface_policy` (critical = alert even without a description, ignore = never alert, and also suppresses flapping, bandwidth, error and discard alerts on that interface — decision D10).

## Scope first
1. Single link or many? `count by (instance) ((ifOperStatus == 2 or ifOperStatus == 7) and on(instance, ifIndex) ifAdminStatus == 1)`. Many ports down at once on one device usually means a line card, PSU or whole-device problem.
2. Check the far end named in ifAlias. Both ends down = cabling/optics; one end only = local port or configuration.
3. If it is a LAG member, confirm the LAG is still up and has enough capacity.

## Steps
1. Look at the last hour of `ifOperStatus`; if `changes(ifOperStatus[1h]) > 2` it is flapping, use the flapping runbook.
2. On the device: Huawei/H3C `display interface <if>` and `display logbuffer`; Cisco `show interface <if>` and `show logging`; Juniper `show interfaces <if> extensive`; Ruijie `show interface <if>`.
3. Optics: Huawei `display transceiver interface <if> verbose`, H3C `display transceiver diagnosis interface <if>`, Cisco `show interfaces <if> transceiver detail`, Juniper `show interfaces diagnostics optics <if>`. Low or no RX power = fiber/patch/far-end TX. Normal RX but still down = speed/duplex/FEC mismatch or wrong optic type. Look back before the drop: `network:transceiver_rx_power:dbm{instance="<device>", port="<if>"} > -30` over the last few hours (readings at or below -30 dBm mean no light; leave them out) and `rate(ifInErrors{instance="<device>", ifName="<if>"}[5m])`. RX falling for hours before the drop, with errors rising behind it, is an optic or fiber degrading (dirty connector, ageing, bend or pinch): replace the patch, clean the end faces or swap the optic rather than just bouncing the port.
4. Copper: check cable and far-end power; compare negotiation results.
5. lowerLayerDown (7): all LAG members or the parent physical port are down; investigate the lower layer.
6. Planned work: create a silence for the interface in Copilot.

## Remediation
Replace patch/optic or escalate to the carrier; move to a spare port and update ifAlias; shut down retired ports so they stop alerting.

## Verify
`ifOperStatus == 1`, no state changes for 10 minutes, and no growth in `rate(ifInErrors[5m])`.
