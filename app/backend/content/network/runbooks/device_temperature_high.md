---
id: device_temperature_high
alerts: [NetworkDeviceTemperatureHigh]
title_zh: 设备温度过高
title_en: High device temperature
tags: [device, hardware, temperature, environment]
---

# 设备温度过高

## 触发条件
`network:device_temperature:celsius` 按传感器类别取每台设备的最高温度，持续 5 分钟超过阈值（决策 D3）：

| sensor_class | 包含的传感器 | 阈值 |
|---|---|---|
| board | 进风口、单板、机箱、ASA/Arista/通用 ENTITY-SENSOR 温度 | 75°C |
| cpu_die | FortiGate `CPU ON-DIE Temperature`、Check Point `CPU Temperature`、迈普 `mpTemperature`（CPU 温度） | 90°C |

cpu_die 单独设阈值的依据：这类传感器测的是处理器芯片结温，常态 60~85°C；x86/ARM 网络处理器的最高结温（Tjmax）一般在 100~105°C，接近时会降频。所以 90°C 告警能留出约 10°C 余量，又不会像 75°C 那样常态误报。部署后建议对照各型号手册的温度上限调整。

## 注意
不同传感器正常温度差别很大：进风口一般 20~35°C，单板/芯片 40~70°C，部分 CPU 芯片温度（如 FortiGate 的 CPU ON-DIE）常态就 70°C 以上。先确认是哪个传感器、它的设备自身阈值是多少。

## 排查步骤
1. 找出是哪个传感器、设备阈值多少：
   - 华为：`hwEntityTemperature{instance="<设备>"}` 对比 `hwEntityTemperatureThreshold`
   - H3C：`hh3cEntityExtTemperature{instance="<设备>"} < 200` 对比 `hh3cEntityExtTemperatureThreshold`
   - Cisco：`ciscoEnvMonTemperatureStatusValue{instance="<设备>"}`，`ciscoEnvMonTemperatureState`（2=warning，3=critical）
   - Juniper：`jnxOperatingTemp{instance="<设备>"}`
2. 同机房其他设备是否一起升温：
   `avg by (site) (network:device_temperature:max_celsius)` 与昨天同时段对比（`offset 1d`）。整个机房升温 → 空调/动环问题，通知机房；只有这一台 → 设备自身。
3. 查风扇：是否有风扇故障告警、风扇是否全速（华为 `hwEntityFanSpeed`、Juniper `jnxOperatingState == 5`）。
4. 登录确认：华为 `display temperature all`、`display fan`；H3C `display environment`、`display fan`；Cisco `show environment all`；Juniper `show chassis environment`；FortiGate `execute sensor list`。
5. 现场检查：风道方向（前进后出 vs 后进前出与机柜冷热通道是否匹配）、挡板/空槽位盖板是否缺失、滤网积灰、机柜内线缆堵塞出风口。

## 处置
- 机房空调故障：通知动环/机房值班，必要时关闭非关键设备降低热负荷。
- 风扇故障：更换风扇模块（多数可热插拔）。
- 风道问题：调整设备风道方向或机柜位置，补齐空槽位盖板。
- 温度达到设备关机阈值前，提前把业务切到冗余设备。

## 恢复确认
温度回到设备阈值以下 10°C，持续 30 分钟。

---

# High device temperature

## Trigger
Hottest sensor per device and sensor class (`network:device_temperature:celsius`) above its threshold for 5 minutes: board 75°C, cpu_die 90°C. CPU die sensors run 60-85°C normally and processors throttle near Tjmax (100-105°C), so 90°C leaves about 10°C of margin.

## Note
Normal values differ by sensor: inlet 20-35°C, boards 40-70°C, some CPU die sensors (e.g. FortiGate CPU ON-DIE) run above 70°C normally. Identify the sensor and its own threshold first.

## Steps
1. Find the sensor and threshold from the vendor metric (hwEntityTemperatureThreshold, hh3cEntityExtTemperatureThreshold, ciscoEnvMonTemperatureState, jnxOperatingTemp).
2. Whole site heating up (`avg by (site)` vs `offset 1d`) = HVAC; a single device = device problem.
3. Check fans: fan alarms or fans at full speed.
4. On device: Huawei `display temperature all`; H3C `display environment`; Cisco `show environment all`; Juniper `show chassis environment`; FortiGate `execute sensor list`.
5. On site: airflow direction vs hot/cold aisle, missing blanking panels, clogged filters, cables blocking exhaust.

## Remediation
Escalate HVAC to facilities; replace failed fans; fix airflow; move traffic to redundant devices before the shutdown threshold.

## Verify
10°C below the device threshold for 30 minutes.
