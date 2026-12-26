---
id: device_power_failure
alerts: [NetworkDevicePowerSupplyFailure]
title_zh: 电源故障
title_en: Power supply failure
tags: [device, hardware, power]
---

# 电源故障

## 触发条件
任一厂商电源状态为故障，持续 1 分钟：华为 `hwEntityPwrState == 2`（不供电）；H3C `hh3cEntityExtErrorStatus` 为 51（psuError）或 61（rpsError），或 `hh3cDevMPowerStatus == 2`；Cisco 交换机 `ciscoEnvMonSupplyState` 为 2/3/4/6，ASA `cefcFRUPowerOperStatus` 不是 on(2)/管理关闭(3)；锐捷 `ruijieSystemPowerStatus` 为 2/5；Juniper 电源部件 `jnxOperatingState == 6`；FortiGate 电源传感器告警；山石 `hillstonePowerStatus` 为 2/3/4（5=unsupport 不报）。深信服没有电源 OID，不覆盖。

## 原理
双电源设备一个电源故障时设备仍运行，但失去冗余；最常见的原因不是电源模块坏了，而是这一路市电/PDU 断了或电源线松了。

## 排查步骤
1. 同机房、同机柜是否多台设备同时报电源故障：
   `count by (site) (ALERTS{alertname="NetworkDevicePowerSupplyFailure", alertstate="firing"})`
   多台同时 → 某一路 PDU/UPS/市电断电，立即通知机房，另一路供电已成单点。
2. 只有一台：登录确认是哪个电源、什么状态：
   - 华为：`display power`、`display alarm active`
   - H3C：`display power`
   - Cisco：`show environment power`
   - Juniper：`show chassis environment pem`、`show chassis alarms`
   - FortiGate：`execute sensor list | grep -i ps`
3. 现场检查：电源模块指示灯、电源线是否插紧、对应 PDU 插座是否有电（换一个已知正常的插座验证）。
4. 未插电源线的空闲电源（例如只接了一路电）也会报故障：确认是否设计如此，是的话在台账里标注并静默该电源，或者拔出不用的电源模块。

## 处置
- 供电问题：恢复 PDU/市电；恢复前避免对另一路供电做任何操作。
- 电源模块故障：更换（热插拔，先确认另一路正常供电再操作），走备件流程。

## 恢复确认
电源状态恢复正常（华为 `hwEntityPwrState == 1`，Cisco `ciscoEnvMonSupplyState == 1`），设备告警清除。

---

# Power supply failure

## Trigger
A PSU reports a fault for 1 minute (Huawei hwEntityPwrState 2; H3C error status 51/61 or hh3cDevMPowerStatus 2; Cisco supply state 2/3/4/6; Ruijie 2/5; Juniper PEM state 6; FortiGate PSU sensor alarm).

## Background
The device keeps running on the other PSU but redundancy is gone. The most common cause is a lost feed (PDU/UPS/utility) or a loose cord, not a broken PSU.

## Steps
1. Several devices in one site/rack at once = a power feed is down; tell facilities immediately, the other feed is now a single point of failure.
2. Single device: identify the PSU (Huawei `display power`, H3C `display power`, Cisco `show environment power`, Juniper `show chassis environment pem`, FortiGate `execute sensor list`).
3. On site: PSU LED, cord, PDU outlet (try a known-good outlet).
4. A PSU intentionally left unplugged also alarms; document it and silence, or remove the module.

## Remediation
Restore the feed without touching the surviving one; hot-swap a failed PSU after confirming the other is healthy.

## Verify
PSU state normal and device alarm cleared.
