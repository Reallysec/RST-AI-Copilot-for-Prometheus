// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState } from 'react'

import { api, type ApiError, type RealtimeAlert } from '@/lib/api'
import { parseRange, resolveRange } from '@/lib/timeRangePicker'
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'
import { networkApi, type CoverageCheck } from '@/lib/networkApi'

/*
 * 「此刻在烧什么」的那几个数，一份口径。
 *
 * 消费者是首页空态上的入口格（OperatingOverview）。阈值（哪些算高危、哪些检查项
 * 算异常）和「取不到怎么写」的规矩集中在这里，改口径只改这一处。
 *
 * 两条贯穿的规矩：
 *   - 每一格各取各的，各失败各的。一个端点挂了不该把另外三个数一起抹掉。
 *   - 取不到写「读不出来」，绝不写 0。「今天没有待处置告警」和「查不到告警」是
 *     两个答案，后者写成 0 会让人以为今天很太平。
 */

export interface Stats {
  total: number
  by_severity: Array<{ key: string; count: number }>
  by_rule: Array<{ key: string; count: number }>
  over_time: Array<{ ts: string; count: number }>
}

export interface Loadable<T> {
  data: T | null
  error: string | null
}

function empty<T>(): Loadable<T> {
  return { data: null, error: null }
}

/** 需要先看的：严重 + 高危。这条线两个页面共用。 */
export function urgentCount(byS: Stats['by_severity'] | undefined): number {
  return (byS ?? [])
    .filter((b) => b.key === 'high' || b.key === 'critical')
    .reduce((n, b) => n + b.count, 0)
}

/** 监控覆盖的三个数，来自 /api/network/coverage。rate = 台账里已采集的设备占比；台账为空时 null。 */
export interface CoverageSummary {
  rate: number | null
  notCollected: number
  uncoveredKeyInterfaces: number
}

export function coverageSummary(checks: CoverageCheck[]): CoverageSummary {
  const nc = checks.find((c) => c.id === 'not_collected')
  const kr = checks.find((c) => c.id === 'key_interface_rules')
  const devices = nc?.devices ?? 0
  const notCollected = nc?.count ?? 0
  return {
    rate: devices > 0 ? Math.round(((devices - notCollected) / devices) * 100) : null,
    notCollected,
    uncoveredKeyInterfaces: kr?.uncovered_interfaces ?? 0,
  }
}

export interface PostureSummary {
  stats: Loadable<Stats>
  urgent: number
  platformBad: Loadable<number>
  analyses: Loadable<number>
  coverage: Loadable<CoverageSummary>
  recent: Loadable<RealtimeAlert[]>
  lastAt: number | null
  refreshing: boolean
  reload: () => Promise<void>
}

export interface PostureOptions {
  /** 时间范围键或序列化字符串（'24h'、'6h'…）。 */
  range: string
  /** 自动刷新间隔，毫秒；不给就不自动刷新。 */
  refreshMs?: number
  /** 要几条最近告警；0（默认）= 这个消费者不需要，不发这个请求。 */
  recentLimit?: number
}

export function usePostureSummary({
  range, refreshMs, recentLimit = 0,
}: PostureOptions): PostureSummary {
  const [stats, setStats] = useState<Loadable<Stats>>(empty())
  const [platformBad, setPlatformBad] = useState<Loadable<number>>(empty())
  const [analyses, setAnalyses] = useState<Loadable<number>>(empty())
  const [coverage, setCoverage] = useState<Loadable<CoverageSummary>>(empty())
  const [recent, setRecent] = useState<Loadable<RealtimeAlert[]>>(empty())
  const [refreshing, setRefreshing] = useState(false)
  const [lastAt, setLastAt] = useState<number | null>(null)

  // 拉取要读最新的时间范围，但不该因为范围变化就重建定时器 —— 那会让自动刷新的
  // 节奏跟着用户点选一起抖。
  const rangeRef = useRef(range)
  useEffect(() => {
    rangeRef.current = range
  }, [range])

  const limitRef = useRef(recentLimit)
  useEffect(() => {
    limitRef.current = recentLimit
  }, [recentLimit])

  /* 代次守卫：30 秒自动刷新（refreshMs）和用户切时间范围会同时在飞，
     先发的慢请求后回来会把新范围的数字盖掉 —— 标签写「7 天」、数字是「24 小时」。
     只认最后一次 reload 的结果。 */
  const reqRef = useRef(0)

  const reload = useCallback(async () => {
    const reqId = ++reqRef.current
    const fresh = () => reqId === reqRef.current
    setRefreshing(true)
    const { since, until } = resolveRange(parseRange(rangeRef.current))
    const settle = <T,>(p: Promise<T>, set: (v: Loadable<T>) => void) =>
      p.then((d) => { if (fresh()) set({ data: d, error: null }) })
        .catch((e) => { if (fresh()) set({ data: null, error: (e as ApiError).message || translate(libCopy, 'loadFailed') }) })

    const limit = limitRef.current
    await Promise.all([
      settle(api.alertsStats({ since, until }), setStats),
      settle(
        api.platformCheckup().then(
          (r) => r.checks.filter((c) => c.verdict === 'fail' || c.verdict === 'warn').length,
        ),
        setPlatformBad,
      ),
      settle(api.analysisList({ limit: 1 }).then((r) => r.total), setAnalyses),
      settle(
        networkApi.coverage().then((r) => {
          // 数据源不通时接口 200 带 error：按「读不出来」处理，不写 0%。
          if (r.error) throw new Error(r.error)
          return coverageSummary(r.checks)
        }),
        setCoverage,
      ),
      limit > 0
        ? settle(api.alertsList({ limit, since, until }).then((r) => r.alerts), setRecent)
        : Promise.resolve(),
    ])
    if (!fresh()) return
    setLastAt(Date.now())
    setRefreshing(false)
  }, [])

  useEffect(() => {
    void reload()
  }, [reload, range])

  useEffect(() => {
    if (!refreshMs) return
    const t = setInterval(() => void reload(), refreshMs)
    return () => clearInterval(t)
  }, [refreshMs, reload])

  return {
    stats,
    urgent: urgentCount(stats.data?.by_severity),
    platformBad,
    analyses,
    coverage,
    recent,
    lastAt,
    refreshing,
    reload,
  }
}
