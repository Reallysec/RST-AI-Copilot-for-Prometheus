---
id: interface_errors
alerts: [NetworkInterfaceErrorRateHigh]
title_zh: 接口错包率过高
title_en: High interface error rate
tags: [interface, errors, crc, physical]
---

# 接口错包率过高

## 触发条件
错包 / 总包 > 0.1% 且错包速率 > 1 pps，持续 10 分钟。`direction=in` 用 ifInErrors，`direction=out` 用 ifOutErrors。台账把接口标为「忽略」（`rst_interface_policy{policy="ignore"}`）时不报，与接口 down、抖动、带宽、错包、丢包一致（决策 D10）。

## 原理
入向错包（CRC、帧对齐错误、超短/超长帧）几乎都是物理层问题：光功率不足、光纤脏污/弯折、网线质量、双工不匹配、对端发送端故障。出向错包少见，多为双工不匹配（晚冲突）或本端硬件故障。

## 排查步骤
1. 看错包是持续还是突发：`rate(ifInErrors{instance="<设备>", ifName="<接口>"}[5m])` 过去 24 小时。持续增长 = 链路劣化；只在流量高峰出现 = 可能与负载相关（硬件缓冲/光功率临界）。
2. 在设备上分类看错误类型：
   - 华为：`display interface <接口>`，看 `CRC`、`Giants`、`Runts`、`Alignments`
   - H3C：`display interface <接口>`，看 `CRC`、`frame`、`overruns`
   - Cisco：`show interface <接口>`，看 `CRC`、`input errors`、`frame`、`runts`、`giants`、`late collision`
   - Juniper：`show interfaces <接口> extensive`，看 `Input errors`、`CRC/Align errors`、`Framing errors`
   全是 CRC → 物理层；Giants 多 → 两端 MTU 不一致（查 `ifMtu`）；late collision → 双工不匹配。
3. 光口查光功率（本端 RX、对端 TX）：华为 `display transceiver interface <接口> verbose`、H3C `display transceiver diagnosis interface <接口>`、Cisco `show interfaces <接口> transceiver detail`。RX 接近下限即劣化。
4. 查对端同一链路的出向错误：对端 ifOutErrors 也高，问题在对端发送端或光模块。
5. 双工：电口两端都设为自协商或都固定同一速率双工。

## 处置
按顺序做，每做一步清零计数器（华为/H3C `reset counters interface <接口>`，Cisco `clear counters <接口>`）后观察 15 分钟：
1. 清洁光纤接头、更换跳线；
2. 更换本端光模块，再换对端光模块；
3. 换设备端口；
4. 专线：带着两端光功率数据联系运营商。

## 恢复确认
`rate(ifInErrors{instance="<设备>", ifName="<接口>"}[5m]) == 0` 持续 30 分钟。

---

# High interface error rate

## Trigger
Errors / total packets > 0.1% and > 1 error/s for 10 minutes. `direction=in` uses ifInErrors, `out` uses ifOutErrors. Interfaces the inventory marks as ignore (`rst_interface_policy{policy="ignore"}`) never raise this alert, consistent with all other interface alerts (decision D10).

## Background
Inbound errors (CRC, alignment, runts/giants) are almost always physical: low optical power, dirty or bent fiber, bad copper, duplex mismatch, faulty far-end transmitter. Outbound errors are rare: late collisions from duplex mismatch or local hardware.

## Steps
1. Constant growth = degrading link; only at traffic peaks = marginal optics or buffer issues.
2. Classify on the device: Huawei/H3C `display interface <if>` (CRC, Giants, Runts); Cisco `show interface <if>` (CRC, input errors, late collision); Juniper `show interfaces <if> extensive`. All CRC = physical; Giants = MTU mismatch (check `ifMtu`); late collisions = duplex mismatch.
3. Check optical RX/TX power on both ends.
4. Check the far end's ifOutErrors for the same link.
5. Make duplex settings consistent on copper links.

## Remediation
Step by step, clearing counters and watching 15 minutes after each: clean connectors / replace patch, replace local then remote optic, move to another port, escalate carrier circuits with power readings.

## Verify
Zero error rate for 30 minutes.
