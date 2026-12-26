---
id: device_fan_failure
alerts: [NetworkDeviceFanFailure]
title_zh: 风扇故障
title_en: Fan failure
tags: [device, hardware, fan]
---

# 风扇故障

## 触发条件
任一厂商风扇状态为故障，持续 1 分钟：华为 `hwEntityFanState == 2`；H3C `hh3cEntityExtErrorStatus == 41` 或 `hh3cDevMFanStatus == 2`；Cisco 交换机 `ciscoEnvMonFanState` 为 2/3/4/6，ASA 风扇传感器 `entSensorStatus == 3`；锐捷 `ruijieSystemFanStatus` 为 2（existnopower）或 5（powerbutabnormal）；Juniper 风扇部件 `jnxOperatingState == 6`；FortiGate 风扇传感器告警；山石 `hillstoneFanStatus` ≥ 2；通用 ENTITY-SENSOR 风扇传感器 nonoperational（深信服、Arista、Palo Alto 及兜底设备走这一条）。告警值即原始状态码。

## 排查步骤
1. 从告警 label 确定是哪个风扇（华为 hwEntityFanSlot/hwEntityFanSn，H3C/通用 entPhysicalName，Cisco ciscoEnvMonFanStatusDescr，Juniper jnxOperatingDescr）。
2. 看温度是否已经上升：`network:device_temperature:max_celsius{instance="<设备>"}`。温度在升 → 按紧急处理。
3. 同一设备是否多个风扇同时故障：多个同时坏通常是风扇框没插紧、风扇框供电或背板问题。
4. 登录确认：华为 `display fan`、`display alarm active`；H3C `display fan`；Cisco `show environment fan`；Juniper `show chassis fan`、`show chassis alarms`；FortiGate `execute sensor list | grep -i fan`。
5. 状态码含义：Cisco 5=notPresent（空槽，不告警）；Juniper 5=runningAtFullSpeed 不是故障但通常说明有其他风扇坏了或过热。

## 处置
1. 现场重新插拔风扇模块（多数机型支持热插拔，操作前确认型号手册，单风扇框机型拔出时间不要超过 1 分钟）。
2. 无效则更换风扇模块，走备件流程（记录设备序列号：华为 `display elabel`，Cisco `show inventory`）。
3. 等待备件期间盯住温度，必要时把业务切到冗余设备。

## 恢复确认
风扇状态恢复正常，温度回落，`display alarm active` / `show chassis alarms` 无风扇告警。

---

# Fan failure

## Trigger
A fan reports a fault for 1 minute (Huawei hwEntityFanState 2; H3C error status 41 or hh3cDevMFanStatus 2; Cisco fan state 2/3/4/6; Ruijie 5; Juniper fan component state 6; FortiGate fan sensor alarm; generic rpm sensor nonoperational). The alert value is the raw state code.

## Steps
1. Identify the fan from alert labels.
2. Check whether temperature is rising; if so treat as urgent.
3. Several fans at once = loose fan tray, tray power or backplane.
4. Confirm: Huawei `display fan`, H3C `display fan`, Cisco `show environment fan`, Juniper `show chassis fan`, FortiGate `execute sensor list`.
5. Cisco 5 = not present (no alert). Juniper 5 = full speed, not a failure but usually a sign of another failed fan or heat.

## Remediation
Reseat the fan module (check hot-swap limits for single-tray models), then replace through RMA (capture serial via `display elabel` / `show inventory`); watch temperature and fail over if needed.

## Verify
Fan state normal, temperature back down, no active fan alarms on the device.
