---
id: bgp_session_down
alerts: [NetworkBgpSessionDown]
title_zh: BGP 会话中断
title_en: BGP session down
tags: [routing, bgp]
---

# BGP 会话中断

## 触发条件
`bgpPeerState != 6`（不在 established）且该会话管理上启用（`bgpPeerAdminStatus == 2`），持续 2 分钟。数据来自标准 BGP4-MIB，只含 IPv4 对等体；人为 `shutdown` 的会话（AdminStatus=1）不报。

## 影响
这条会话承载的路由被撤销，流量改走其他路径。冗余足够时业务不中断，但剩下的路径可能被挤满（同时看带宽告警）；没有冗余时，对应网段不可达。

## 排查步骤
1. 先看承载会话的物理链路：会话的本端地址 `bgpPeerLocalAddr` 对应哪个接口，这个接口是否 down、是否在抖、有没有错包：
   `ifOperStatus{instance="<设备>"} == 2`，`changes(ifOperStatus{instance="<设备>"}[30m])`，`rate(ifInErrors{instance="<设备>"}[5m])`
   接口有问题 → 先按接口中断 / 抖动 / 错包手册处理，BGP 只是跟着断。光口再看收光功率：`network:transceiver_rx_power:dbm{instance="<设备>"}`。
2. 链路正常：对端是否可达（ping 对端地址）、会话两端是否都显示中断。只有一端断 → 查该端配置和日志。
3. 状态值的含义：1 idle（未发起或被抑制）、2 connect / 3 active（TCP 建不起来：路由、ACL、TTL 安全检查）、4 opensent / 5 openconfirm（OPEN 报文协商失败：AS 号、认证、能力不匹配）。
4. 设备日志：
   - 华为：`display bgp peer`、`display logbuffer | include BGP`
   - H3C：`display bgp peer ipv4`、`display logbuffer | include BGP`
   - Cisco：`show bgp ipv4 unicast summary`、`show logging | include BGP`
   - Juniper：`show bgp summary`、`show log messages | match bgp`
5. 最近是否改过配置（对端 AS、密码、策略、BFD）：查变更记录，与中断时间对齐。

## 恢复确认
`bgpPeerState == 6` 且 `bgpPeerFsmEstablishedTime` 持续增长 30 分钟，没有再次抖动。

---

# BGP session down

## Trigger
`bgpPeerState != 6` (not established) for an administratively enabled session (`bgpPeerAdminStatus == 2`) for 2 minutes. Standard BGP4-MIB, IPv4 peers only; sessions shut down on purpose (AdminStatus 1) are not reported.

## Impact
Routes learnt over the session are withdrawn and traffic moves to other paths. With enough redundancy the service survives but the remaining paths may saturate (watch bandwidth alerts); without it, the prefixes become unreachable.

## Steps
1. Check the physical link under the session first: which interface owns `bgpPeerLocalAddr`, is it down, flapping or taking errors? If so, follow the interface runbooks; BGP is only following. For optics also check `network:transceiver_rx_power:dbm`.
2. Link fine: is the peer reachable, and do both ends see the session down?
3. State meaning: 1 idle, 2 connect / 3 active (TCP not establishing: routing, ACL, TTL security), 4 opensent / 5 openconfirm (OPEN negotiation failing: AS, authentication, capabilities).
4. Device logs: Huawei `display bgp peer`; H3C `display bgp peer ipv4`; Cisco `show bgp ipv4 unicast summary`; Juniper `show bgp summary`.
5. Recent configuration changes (peer AS, password, policy, BFD) aligned with the outage time.

## Verify
`bgpPeerState == 6` with `bgpPeerFsmEstablishedTime` growing for 30 minutes and no further flaps.
