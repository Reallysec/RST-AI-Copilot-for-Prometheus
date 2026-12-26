---
id: bgp_session_flapping
alerts: [NetworkBgpSessionFlapping]
title_zh: BGP 会话抖动
title_en: BGP session flapping
tags: [routing, bgp, flapping]
---

# BGP 会话抖动

## 触发条件
`increase(bgpPeerFsmEstablishedTransitions[15m]) > 2`：15 分钟内会话重新进入 established 超过 2 次。每次抖动都是一次断开 + 重建，所以会话可能大部分时间显示 established，会话中断告警（要求持续 2 分钟不在 established）并不会响。

## 影响
每次重建都会撤销再通告路由，引起全网路由收敛；开了路由衰减（dampening）的对端会把这条路径的路由抑制一段时间，流量长期绕行，备用路径可能被挤满。抖动看起来像路由问题，但**多数根因在下面的物理链路**。

## 排查步骤
1. 先看承载会话的接口是否同时在抖或出错包：
   `changes(ifOperStatus{instance="<设备>"}[15m])`，`rate(ifInErrors{instance="<设备>"}[5m])`
   接口在抖 → BGP 只是跟着抖，按接口抖动手册查物理层；光口查收光功率是否在下降：
   `deriv(hh3cTransceiverCurRXPower{instance="<设备>"}[1h]) / 100 * 3600`（H3C，dB/小时）
2. 接口稳定、没有错包：查会话保活。保持时间（hold time）太短、BFD 参数太激进、链路拥塞丢掉 keepalive 都会让会话超时重建。看同链路利用率是否接近打满：`rate(ifHCOutOctets{instance="<设备>"}[5m]) * 8 / (ifHighSpeed * 1e6)`。
3. 只有一个对等体抖还是多个？同一设备多个会话一起抖 → 查设备 CPU（控制面过载）：`network:device_cpu_usage:max_percent`。
4. 设备日志：华为 / H3C `display logbuffer | include BGP`，Cisco `show logging | include BGP-5-ADJCHANGE`，Juniper `show log messages | match bgp`，看断开原因（hold timer expired、BFD down、notification）。
5. 处置：物理层问题先处理物理层；确属协议参数问题，再调整 hold time / BFD 间隔。

## 恢复确认
`increase(bgpPeerFsmEstablishedTransitions[30m]) == 0`，会话 `bgpPeerFsmEstablishedTime` 持续增长。

---

# BGP session flapping

## Trigger
`increase(bgpPeerFsmEstablishedTransitions[15m]) > 2`: the session re-established more than twice in 15 minutes. Each flap is a drop plus a re-establish, so the session may read established most of the time and the session-down alert (2 minutes not established) never fires.

## Impact
Every re-establish withdraws and re-advertises routes; peers with dampening suppress the path for a while, keeping traffic on the backup path, which may saturate. It looks like a routing problem, but **the root cause is usually the physical link underneath**.

## Steps
1. Is the interface under the session flapping or taking errors too? `changes(ifOperStatus[15m])`, `rate(ifInErrors[5m])`. If so, BGP is only following: work the physical layer, and for optics check whether receive power is fading (`deriv(hh3cTransceiverCurRXPower[1h]) / 100 * 3600`, dB per hour on H3C).
2. Interface stable and clean: check keepalives. Short hold timers, aggressive BFD, or congestion dropping keepalives all cause timeouts; check link utilisation.
3. One peer or many? Many sessions on one device flapping together points at control-plane load (CPU).
4. Logs (hold timer expired, BFD down, notification): Huawei / H3C `display logbuffer | include BGP`; Cisco `show logging | include BGP-5-ADJCHANGE`; Juniper `show log messages | match bgp`.
5. Fix the physical layer first; tune hold time / BFD only for genuine protocol issues.

## Verify
`increase(bgpPeerFsmEstablishedTransitions[30m]) == 0` and `bgpPeerFsmEstablishedTime` growing.
