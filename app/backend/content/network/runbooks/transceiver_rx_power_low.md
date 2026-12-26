---
id: transceiver_rx_power_low
alerts: [NetworkTransceiverRxPowerLow]
title_zh: 光模块收光功率过低
title_en: Low transceiver receive power
tags: [transceiver, optics, dom, physical]
---

# 光模块收光功率过低

## 触发条件
`network:transceiver_rx_power:dbm` 低于设备自带的预警下限（`network:transceiver_rx_power_low_warn:dbm`）持续 5 分钟。两个录制规则统一了单位：H3C 读 `hh3cTransceiverCurRXPower`（0.01 dBm），阈值 `hh3cTransceiverRcvPwrLoWarn` 是 0.1 微瓦，要换算成 dBm；Cisco 读 entSensorType=14 的「<端口> Receive Power Sensor」，阈值取 lessThan/lessOrEqual 里最高的一条。读数在 -30 dBm 以下视为无光（端口 down），交给接口中断告警。

## 影响
设备的预警下限通常离接收灵敏度只差一两个 dB。越线时链路往往已经开始出 CRC 错包，再往下就会间歇失光、接口抖动，跑在上面的 BGP/OSPF 邻居跟着断开重连。**这条告警响得晚**：光功率是慢慢掉下来的，下降过程中没有任何原生告警。

## 排查步骤
1. 看下降过程，判断是突然掉还是慢慢衰减：
   `network:transceiver_rx_power:dbm{instance="<设备>", port="<端口>"}`（看 24 小时到 7 天）
   斜率：`deriv(hh3cTransceiverCurRXPower{instance="<设备>", ifName="<端口>"}[1h]) / 100 * 3600`（dB/小时）
   慢慢衰减多为连接头脏污、光纤弯折或模块老化；突然掉多为跳线被碰、熔接点断。
2. 同口是否已经出错包：`rate(ifInErrors{instance="<设备>", ifName="<端口>"}[5m])`。已有错包说明业务已受影响。
3. 对端发光是否正常：在对端设备上查同一条链路的发光（H3C `hh3cTransceiverCurTXPower`，Cisco「Transmit Power Sensor」）。对端发光正常、本端收光低 → 问题在光纤路径或连接头；对端发光也低 → 对端模块问题。
4. 同一台设备、同一配线架的其他光口是否也在下降：`bottomk(10, network:transceiver_rx_power:dbm > -30)`。多个口同时下降，查配线架和光缆；只有一个口，按单条链路处理。
5. 登录设备核对：
   - H3C：`display transceiver diagnosis interface <端口>`、`display transceiver alarm interface <端口>`
   - Cisco：`show interfaces <端口> transceiver detail`
   - 华为：`display transceiver interface <端口> verbose`
6. 处置：先清洁两端连接头（光纤清洁笔/清洁盒），无效再换跳线、换光模块；换之前确认有冗余链路承载流量。

## 恢复确认
收光功率回到正常区间（一般比预警下限高 3 dB 以上）并稳定 30 分钟，同口错包不再增长。

---

# Low transceiver receive power

## Trigger
`network:transceiver_rx_power:dbm` below the device's own low-warning threshold (`network:transceiver_rx_power_low_warn:dbm`) for 5 minutes. The two recording rules normalise units: H3C reports `hh3cTransceiverCurRXPower` in hundredths of dBm while its threshold `hh3cTransceiverRcvPwrLoWarn` is in tenths of a microwatt; Cisco reports entSensorType 14 sensors named "<port> Receive Power Sensor", and the highest lessThan/lessOrEqual threshold is used. Readings below -30 dBm mean no light (port down) and are left to the interface-down alert.

## Impact
Low-warning thresholds sit one or two dB above receiver sensitivity. By the time this fires the link is often already taking CRC errors; further down it loses light intermittently, flaps, and drags BGP/OSPF sessions with it. **This alert fires late**: optics usually fade slowly, and nothing alerts during the fade.

## Steps
1. Sudden drop or slow fade? `network:transceiver_rx_power:dbm{instance="<device>", port="<port>"}` over 24 h to 7 d; slope `deriv(hh3cTransceiverCurRXPower[1h]) / 100 * 3600` (dB per hour). Slow fades are dirty connectors, bent fibre or ageing optics; sudden drops are disturbed patch cords or broken splices.
2. Errors on the same port already? `rate(ifInErrors{instance="<device>", ifName="<port>"}[5m])`.
3. Far-end transmit power normal? If yes, the fibre path or connectors are at fault; if low, the far-end optic.
4. Other optics on the same device or patch panel fading too? `bottomk(10, network:transceiver_rx_power:dbm > -30)`.
5. On the device: H3C `display transceiver diagnosis interface <port>`; Cisco `show interfaces <port> transceiver detail`; Huawei `display transceiver interface <port> verbose`.
6. Clean both connectors first, then replace the patch cord, then the optic; make sure a redundant link carries the traffic before touching it.

## Verify
Receive power back in the normal range (typically 3 dB or more above the warning threshold) and steady for 30 minutes, with no error growth on the port.
