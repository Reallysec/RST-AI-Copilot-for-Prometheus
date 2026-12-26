---
id: firewall_ha
alerts: [NetworkFirewallHaFailover, NetworkFirewallHaUnitDown, NetworkFirewallHaOutOfSync]
title_zh: 防火墙双机热备切换 / 未同步
title_en: Firewall HA failover / out of sync
tags: [firewall, ha, failover]
---

# 防火墙双机热备切换 / 未同步

## 触发条件
- NetworkFirewallHaFailover：过去 10 分钟内 HA 角色发生变化。来源：华为 USG `hwVgmpGroupCfgState`（3=master，4=slave）、Cisco ASA 主单元 `cfwHardwareStatusValue{cfwHardwareType="6"}`、山石 `hillstoneSysHAStatus`、Palo Alto `panSysHAState` 和 Check Point `haState`（状态在 label 里，10 分钟内出现过两种状态即切换）。
  不覆盖：Juniper SRX 机箱集群切换（只有 trap，决策 D8）、H3C RBM、锐捷 RG-WALL、深信服（没有核实过的 OID）。
- NetworkFirewallHaUnitDown：只对台账标记 `rst_device_ha_configured == 1` 的设备生效（决策 D6）。ASA 任一单元 down(3)/error(4)，华为 VGMP 状态不是 master/slave，山石 HA 状态为 none/init，持续 5 分钟——冗余已经没了。
- NetworkFirewallHaOutOfSync：FortiGate 在 HA 模式下某成员 `fgHaStatsSyncStatus == 0` 持续 15 分钟。

## 排查步骤（切换）
1. 确认现在谁是主：
   - 华为 USG：`display hrp state verbose`
   - H3C SecPath：`display remote-backup-group status`
   - Cisco ASA：`show failover`、`show failover history`（会写明切换原因，如 `Interface check`、`HELLO not heard from mate`）
   - Juniper SRX：`show chassis cluster status`、`show chassis cluster information`（含切换历史和原因）
   - FortiGate：`get system ha status`、`diagnose sys ha history read`
2. 找切换原因：
   - 被监控接口 down：查主设备接口 `ifOperStatus{instance="<原主>"}` 在切换时刻是否 down；
   - 心跳线中断：查心跳口状态，心跳全断会导致双主（split brain），两台都认为自己是主，流量异常，最危险；
   - 设备重启/崩溃：`sysUpTime{instance="<原主>"} / 100 < 3600`；
   - 人为切换：查变更记录。
3. 确认业务：切换后会话是否同步（会话不同步时已有长连接会中断）、路由/ARP 是否收敛、上下游交换机 MAC 表是否更新。

## 排查步骤（未同步）
1. FortiGate：`diagnose sys ha checksum cluster` 对比各成员配置校验和，找出不一致的配置段；
2. 常见原因：在备机上直接改了配置、两台固件版本不同、心跳带宽不足、证书/许可不一致；
3. 必要时 `execute ha synchronize start` 手动触发同步。

## 处置
- 接口/链路故障引起的切换：修复原主的故障接口，确认稳定后再决定是否切回（抢占配置要谨慎，避免来回切）。
- 双主：立即断开其中一台的业务口或关闭其 HA 优先级，恢复心跳后再恢复。
- 未同步：修正不一致的配置/版本，重新同步。

## 恢复确认
两台角色明确（一主一备），会话/配置同步状态正常，10 分钟内无新的切换。

---

# Firewall HA failover / out of sync

## Trigger
- NetworkFirewallHaFailover: HA role changed in the last 10 minutes (Huawei VGMP state, ASA primary unit status, Hillstone HA status, Palo Alto / Check Point HA state labels). Not covered: SRX chassis cluster (trap only), H3C RBM, Ruijie RG-WALL, Sangfor.
- NetworkFirewallHaUnitDown: only for devices with `rst_device_ha_configured == 1`; an ASA unit down/error, Huawei VGMP not master/slave, or Hillstone HA none/init for 5 minutes.
- NetworkFirewallHaOutOfSync: a FortiGate HA member unsynchronized for 15 minutes.

## Failover steps
1. Who is active now: Huawei `display hrp state verbose`; H3C `display remote-backup-group status`; ASA `show failover`, `show failover history`; SRX `show chassis cluster status` / `information`; FortiGate `get system ha status`, `diagnose sys ha history read`.
2. Why: monitored interface down, heartbeat loss (split brain is the worst case), reboot/crash (`sysUpTime`), or a manual switch.
3. Check service impact: session sync, routing/ARP convergence, upstream MAC tables.

## Out-of-sync steps
FortiGate `diagnose sys ha checksum cluster` to find the differing section; common causes are edits on the secondary, firmware mismatch, heartbeat bandwidth; `execute ha synchronize start` to resync.

## Remediation
Fix the failed interface before failing back (be careful with preemption); in split brain isolate one unit immediately; fix config/firmware mismatch and resync.

## Verify
Clear active/standby roles, sync healthy, no further failovers for 10 minutes.
