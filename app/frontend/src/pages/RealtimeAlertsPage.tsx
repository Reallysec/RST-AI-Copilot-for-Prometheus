// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { useVirtualizer } from '@tanstack/react-virtual'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Activity02Icon, ArrowUp01Icon, BellRingIcon, Bookmark01Icon, Cancel01Icon, CheckIcon, ChevronRightIcon,
  CopyIcon, ExternalLinkIcon, Layers01Icon, ListChecksIcon, Loading03Icon, NotificationOff01Icon, PauseIcon,
  PlayIcon, RadioIcon, Search01Icon, SparklesIcon, TaskDone02Icon, TriangleAlertIcon, WifiDisconnected01Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { Route as AlertsRoute } from '@/routes/_app/alerts'
import { api, type AlertSyncStatus, type ApiError, type RealtimeAlert } from '@/lib/api'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { TrendCard, type TrendStat } from '@/components/charts/trend-card'
import { SummaryCards, type SummaryCardData } from '@/components/shared/summary-cards'
import { useLang, useT, translate, uiLocale } from '@/lib/i18n'
import { severityLabel } from '@/lib/severity'
import { alertsCopy, type AlertsKey } from '@/locales/alerts'
import { commonCopy } from '@/locales/common'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { GatedButton } from '@/components/gated-button'
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Pill } from '@/components/ui/Pill'
import { Checkbox } from '@/components/ui/checkbox'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { StatusSelect } from '@/components/triage/StatusSelect'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { SilenceDialog } from '@/components/alerts/SilenceDialog'
import { alertsApi } from '@/lib/alertsApi'
import {
  annotationText, applyLiveEvent, buildDisplayItems, catchUpBuffer, catchUpList, formatTs, leavesHole, matchesFilters,
  type Filters,
} from '@/lib/alertsFeed'
import { openAlertStream } from '@/lib/alertStream'
import { setHandoff } from '@/lib/handoff'
import { TimeRangePicker } from '@/components/shared/time-range-picker'
import { parseRange, resolveRange, serializeRange } from '@/lib/timeRangePicker'
import { syncWarning } from '@/lib/syncHealth'
import { alertStatus, markNow, statusFor, statusLabel, type Marks, type TriageStatus } from '@/lib/triageStatus'
import { cn, httpUrl } from '@/lib/utils'
import { BlockError, BlockLoading } from '@/components/shared/block-states'

/*
 * 实时告警 — 数据源是 Alertmanager：网关定时拉取，写进告警历史（PostgreSQL），
 * 每次变化（新告警、静默/抑制、恢复）经 SSE 推到这里。列表读历史（分页），
 * 实时事件按筛选合并进来；离开顶部或手动暂停时先攒着。
 */

const PAGE_SIZE = 50
/** 重连后重新拉取：已加载的条数再加这么多，断线期间新来的才装得下。上限是后端的。 */
const CATCH_UP_EXTRA = 200
const MAX_LIMIT = 500
const ROW_EST = 56
const OVERSCAN = 8
const Q_DEBOUNCE_MS = 400
const TOP_THRESHOLD_PX = 8
const VIEWS_KEY = 'rst.alertViews.v2'
const UNDO_MS = 10_000
const STATS_REFRESH_MS = 30_000

const RANGE_MS: Record<string, number> = {
  '1h': 3_600_000,
  '6h': 21_600_000,
  '24h': 86_400_000,
  '7d': 604_800_000,
}
const ALERT_PRESETS = ['5m', '15m', '1h', '6h', '24h', '7d']

/** D4：只有两级严重度。 */
const SEVERITIES = ['critical', 'warning'] as const
const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-destructive)',
  warning: 'var(--color-warning)',
}
const SEV_TONE: Record<string, 'sev-critical' | 'sev-medium'> = { critical: 'sev-critical', warning: 'sev-medium' }

/** 告警状态（Alertmanager 的 state，加上历史里的 resolved）。'' = 全部。 */
const STATES: Array<{ value: string; key: AlertsKey }> = [
  { value: 'open', key: 'stateOpen' },
  { value: 'active', key: 'stateActive' },
  { value: 'suppressed', key: 'stateSuppressed' },
  { value: 'resolved', key: 'stateResolved' },
  { value: '', key: 'filterAll' },
]
const STATE_KEY: Record<string, AlertsKey> = {
  active: 'stateActive', suppressed: 'stateSuppressed', resolved: 'stateResolved',
}
const STATE_TONE: Record<string, 'blue' | 'gray' | 'sev-info'> = {
  active: 'blue', suppressed: 'gray', resolved: 'sev-info',
}

const OVERVIEW_RANGES: { value: string; label: AlertsKey }[] = [
  { value: '1h', label: 'range1h' },
  { value: '6h', label: 'range6h' },
  { value: '24h', label: 'range24h' },
  { value: '7d', label: 'range7d' },
]

function formatBucket(ts: string, range: string) {
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  if (range === '7d') return `${d.getMonth() + 1}/${d.getDate()}`
  if (range === '1h' || range === '6h') return `${hh}:${mm}`
  return `${hh}:00`
}

/** 送去调查的文档：扁平标签 + annotations（AI 核心流的 /api/investigate-alert 两种都收）。 */
function alertToDoc(a: RealtimeAlert): Record<string, unknown> {
  return {
    ...a.labels,
    annotations: a.annotations,
    '@timestamp': a.starts_at,
    startsAt: a.starts_at,
    fingerprint: a.fingerprint,
  }
}

interface SavedView extends Filters {
  name: string
}

function loadViews(): SavedView[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(VIEWS_KEY) ?? '[]')
    return Array.isArray(parsed) ? (parsed as SavedView[]) : []
  } catch {
    return []
  }
}

/* 数据 + SSE + 分页 + 暂停缓冲。refs 给只挂一次的 SSE 回调读最新状态。 */
function useAlertFeed(filters: Filters) {
  const [alerts, setAlerts] = useState<RealtimeAlert[]>([])
  const [buffer, setBuffer] = useState<RealtimeAlert[]>([])
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [hasMore, setHasMore] = useState(true)
  const [history, setHistory] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [connected, setConnected] = useState(false)
  const [manualPaused, setManualPaused] = useState(false)
  const [atTop, setAtTop] = useState(true)

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const mountedRef = useRef(true)
  const atTopRef = useRef(true)
  const manualPausedRef = useRef(false)
  const filtersRef = useRef(filters)
  const sinceRef = useRef<string | undefined>(undefined)
  const untilRef = useRef<string | undefined>(undefined)
  const alertsRef = useRef<RealtimeAlert[]>([])
  const bufferRef = useRef<RealtimeAlert[]>([])
  const hasMoreRef = useRef(true)
  const loadingMoreRef = useRef(false)
  // 断线期间新来的比一次能拉到的还多：缓冲和列表之间缺一段，看新告警时整个换掉列表。
  const holeRef = useRef(false)
  const touchedRef = useRef(new Set<string>())
  /** 流上收到的变化数。概览按它决定要不要重算，只有恢复没有新告警时也会变。 */
  const changesRef = useRef(0)
  const [reconnects, setReconnects] = useState(0)

  useEffect(() => {
    filtersRef.current = filters
    alertsRef.current = alerts
    bufferRef.current = buffer
    manualPausedRef.current = manualPaused
    hasMoreRef.current = hasMore
    loadingMoreRef.current = loadingMore
  })

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  const query = useCallback((f: Filters, extra: { before?: string; limit?: number } = {}) => {
    return api.alertsList({
      limit: PAGE_SIZE,
      severity: f.severity || undefined,
      state: f.state || undefined,
      q: f.q || undefined,
      since: sinceRef.current,
      until: untilRef.current,
      ...extra,
    })
  }, [])

  useEffect(() => {
    let alive = true
    const { since, until } = resolveRange(parseRange(filters.timeRange))
    sinceRef.current = since
    untilRef.current = until
    setLoading(true)
    setError(null)
    setBuffer([])
    holeRef.current = false
    setHasMore(true)
    query(filters)
      .then((r) => {
        if (!alive) return
        setAlerts(r.alerts)
        setHistory(r.history !== false)
        setHasMore(r.history !== false && r.alerts.length >= PAGE_SIZE)
      })
      .catch((e) => alive && setError((e as ApiError).message || translate(alertsCopy, 'errLoad')))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [filters, query])

  const loadMore = useCallback(() => {
    if (loadingMoreRef.current || !hasMoreRef.current) return
    const oldest = alertsRef.current[alertsRef.current.length - 1]
    if (!oldest) return
    loadingMoreRef.current = true
    setLoadingMore(true)
    const f = filtersRef.current
    query(f, { before: oldest['@timestamp'] })
      .then((r) => {
        if (!mountedRef.current || filtersRef.current !== f) return
        const seen = new Set(alertsRef.current.map((a) => a.alert_id))
        const fresh = r.alerts.filter((a) => !seen.has(a.alert_id))
        setAlerts((prev) => [...prev, ...fresh.filter((a) => !prev.some((p) => p.alert_id === a.alert_id))])
        // 整页都是已在列表里的 id = 游标推不动（同一时刻开始的告警超过一页），收摊。
        setHasMore(fresh.length > 0 && r.alerts.length >= PAGE_SIZE)
      })
      .catch((e) => {
        if (mountedRef.current && filtersRef.current === f) {
          setError((e as ApiError).message || translate(alertsCopy, 'errLoadMore'))
        }
      })
      .finally(() => {
        loadingMoreRef.current = false
        if (mountedRef.current) setLoadingMore(false)
      })
  }, [query])

  const flushBuffer = useCallback(() => {
    const buf = bufferRef.current
    if (holeRef.current) {
      holeRef.current = false
      setAlerts(buf)
      setHasMore(true)
    } else if (buf.length) {
      setAlerts((prev) => {
        let list = prev
        for (const a of [...buf].reverse()) list = applyLiveEvent(list, a).list
        return list
      })
    }
    setBuffer([])
    scrollRef.current?.scrollTo({ top: 0 })
    atTopRef.current = true
    setAtTop(true)
  }, [])

  const handleScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const top = el.scrollTop <= TOP_THRESHOLD_PX
    const wasTop = atTopRef.current
    atTopRef.current = top
    setAtTop(top)
    if (top && !wasTop && !manualPausedRef.current) flushBuffer()
  }, [flushBuffer])

  /* 断线期间的变化服务端不会补发，重连后把当前查询重拉一遍，位置、暂停和已加载的
     旧页都不动。请求在路上时又到的事件比这份结果新，以事件为准。 */
  const catchUp = useCallback(() => {
    setReconnects((n) => n + 1)
    const f = filtersRef.current
    const touched = new Set<string>()
    touchedRef.current = touched
    const limit = Math.min(MAX_LIMIT, alertsRef.current.length + CATCH_UP_EXTRA)
    query(f, { limit })
      .then((r) => {
        if (!mountedRef.current || filtersRef.current !== f || touchedRef.current !== touched) return
        const u = { fresh: r.alerts, complete: r.alerts.length < limit, touched, state: f.state }
        const hold = manualPausedRef.current || !atTopRef.current
        const before = alertsRef.current
        if (hold) {
          if (leavesHole(before, u)) holeRef.current = true
          setBuffer((prev) => catchUpBuffer(prev, before, u))
        } else {
          setBuffer([])
        }
        setAlerts((prev) => catchUpList(prev, u, hold))
        setHasMore(r.history !== false && !u.complete)
        setError(null)
      })
      .catch((e) => {
        if (mountedRef.current && filtersRef.current === f) {
          setError((e as ApiError).message || translate(alertsCopy, 'errLoad'))
        }
      })
  }, [query])

  // SSE：新告警按筛选决定进不进来；已在列表里的告警（静默、恢复）原地更新，不受暂停影响。
  useEffect(() => openAlertStream({
    onConnected: setConnected,
    onCaughtUp: catchUp,
    onEvent: (ev) => {
      changesRef.current += 1
      touchedRef.current.add(ev.alert_id)
      if (alertsRef.current.some((a) => a.alert_id === ev.alert_id)) {
        setAlerts((prev) => applyLiveEvent(prev, ev).list)
        return
      }
      if (!ev.alertname || !matchesFilters(ev as RealtimeAlert, filtersRef.current, sinceRef.current, untilRef.current)) return
      if (manualPausedRef.current || !atTopRef.current) {
        setBuffer((prev) => applyLiveEvent(prev, ev).list)
      } else {
        setAlerts((prev) => applyLiveEvent(prev, ev).list)
      }
    },
  }), [catchUp])

  return {
    alerts, buffer, loading, loadingMore, hasMore, history, error, connected, manualPaused,
    setManualPaused, atTop, scrollRef, handleScroll, flushBuffer, loadMore, setAlerts, changesRef, reconnects,
  }
}

type Stats = Awaited<ReturnType<typeof api.alertsStats>>

/* 概览读服务端聚合（整个窗口），不是已经滚出来的那几行。严重度筛选不传：它正是要画的东西。 */
function useAlertStats(range: string, q: string, tick: string) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    const ms = RANGE_MS[range]
    void api
      .alertsStats({ since: ms ? new Date(Date.now() - ms).toISOString() : undefined })
      .then((r) => {
        if (!live) return
        setStats(r)
        setError(null)
      })
      .catch((e) => {
        if (!live) return
        setStats(null)
        setError(e instanceof Error ? e.message : String(e))
      })
    return () => {
      live = false
    }
  }, [range, q, tick])
  return { stats, error }
}

export default function RealtimeAlertsPage() {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  const navigate = useNavigate()
  const { alert: deepLinkAlert, rule: deepLinkRule } = AlertsRoute.useSearch()
  const clearDeepLink = AlertsRoute.useNavigate()
  const [investigate, setInvestigate] = useState<RealtimeAlert | null>(null)
  const [silencing, setSilencing] = useState<RealtimeAlert | null>(null)
  const [severity, setSeverity] = useState('')
  const [state, setState] = useState('open')
  const [timeRange, setTimeRange] = useState('')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  const [grouped, setGrouped] = useState(true)
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [selected, setSelected] = useState<RealtimeAlert | null>(null)
  const [views, setViews] = useState<SavedView[]>(() => loadViews())
  const [viewName, setViewName] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setQ(qInput.trim()), Q_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [qInput])

  /* ?rule= 落成搜索词（输入框和生效值都写，否则输入框空着、列表却被筛着）。 */
  useEffect(() => {
    if (!deepLinkRule) return
    setQInput(deepLinkRule)
    setQ(deepLinkRule)
    void clearDeepLink({ search: (prev) => ({ ...prev, rule: undefined }), replace: true })
  }, [deepLinkRule, clearDeepLink])

  /* ?alert=<fingerprint> 直接打开详情，不依赖它在不在当前页。 */
  useEffect(() => {
    if (!deepLinkAlert) return
    let alive = true
    void api.alertDetail(deepLinkAlert).then((d) => { if (alive) setSelected(d) }).catch(() => {})
    void clearDeepLink({ search: (prev) => ({ ...prev, alert: undefined }), replace: true })
    return () => { alive = false }
  }, [deepLinkAlert, clearDeepLink])

  const filters = useMemo<Filters>(() => ({ severity, state, q, timeRange }), [severity, state, q, timeRange])
  const sync = useSyncStatus()
  const filtersActive = !!severity || state !== 'open' || !!q || !!timeRange
  const [overviewRange, setOverviewRange] = useState('24h')
  const feed = useAlertFeed(filters)
  const { alerts, buffer, loading, loadingMore, hasMore, error, connected, manualPaused, setManualPaused, atTop, loadMore, changesRef, reconnects } = feed

  /* 处置（团队共享，和分诊同一套机制、各自的命名空间）。标记不是删除。 */
  const [marks, setMarks] = useState<Marks>({})
  const [showHandled, setShowHandled] = useState(false)
  const [picked, setPicked] = useState<Map<string, RealtimeAlert>>(() => new Map())
  const [dispoWarn, setDispoWarn] = useState<string | null>(null)
  useEffect(() => {
    void alertStatus.loadStatuses().then(setMarks)
  }, [reconnects])

  /* 同一条告警再次触发时指纹不变：早于这次开始时间的标记不算数，否则它会替全班藏起来。 */
  const statusOf = useCallback((a: RealtimeAlert) => statusFor(marks, a.alert_id, a.starts_at), [marks])
  const visibleAlerts = useMemo(
    () => (showHandled ? alerts : alerts.filter((a) => !['handled', 'fp'].includes(statusOf(a)))),
    [alerts, statusOf, showHandled],
  )
  const closedCount = alerts.length - visibleAlerts.length

  /* 概览每 30s 看一次有没有变化，不跟着每条实时告警重算；重连后马上重算。 */
  const [statsTick, setStatsTick] = useState(0)
  useEffect(() => {
    const id = window.setInterval(() => setStatsTick(changesRef.current), STATS_REFRESH_MS)
    return () => window.clearInterval(id)
  }, [changesRef])
  const { stats, error: statsError } = useAlertStats(overviewRange, q, `${statsTick}:${reconnects}`)

  const ratePoints = useMemo(
    () => (stats?.over_time ?? []).map((p) => ({ period: formatBucket(p.ts, overviewRange), value: p.count })),
    [overviewRange, stats],
  )
  const sevSlices = useMemo<DonutSlice[]>(
    () => SEVERITIES.map((s) => ({
      key: s,
      name: severityLabel(s),
      count: stats?.by_severity.find((r) => r.key === s)?.count ?? 0,
      color: SEV_FILL[s],
    })),
    [stats],
  )
  const critical = stats?.by_severity.find((r) => r.key === 'critical')?.count ?? 0
  const openNow = (stats?.by_state ?? []).filter((r) => r.key !== 'resolved').reduce((n, r) => n + r.count, 0)
  const num = useCallback((n: number) => (stats ? n.toLocaleString(uiLocale()) : '—'), [stats])

  const summaryCards = useMemo<SummaryCardData[]>(() => [
    {
      id: 'total',
      title: `${num(stats?.total ?? 0)} ${t('kpiAlertsUnit')}`,
      description: t('sumTotalDesc', { range: t(OVERVIEW_RANGES.find((r) => r.value === overviewRange)?.label ?? 'range24h') }),
      icon: <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} aria-hidden="true" />,
      iconBg: 'bg-primary',
    },
    {
      id: 'critical',
      title: num(critical),
      description: t('sumCriticalDesc'),
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
      iconBg: stats && critical > 0 ? 'bg-destructive' : 'bg-success',
    },
    {
      id: 'open',
      title: num(openNow),
      description: t('sumOpenDesc'),
      icon: <HugeiconsIcon icon={TaskDone02Icon} strokeWidth={2} aria-hidden="true" />,
      iconBg: 'bg-info',
    },
    // 原来还有第四张「推送状态」卡，和页头的连接药丸说的是同一件事。
  ], [stats, t, overviewRange, critical, openNow, num])

  const overviewStats = useMemo<TrendStat[]>(() => {
    // 总数和严重数上面的摘要卡已经各有一格，这里只留卡上没有的「最吵的规则」。
    const top = stats?.by_rule?.[0]
    return [
      { id: 'top', label: t('kpiNoisiest'), value: top ? String(top.count) : '—', note: top?.key,
        icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" /> },
    ]
  }, [stats, t])

  /** 标记这些告警；返回真正记下来的那几条，服务端拒绝的已经退回原样。 */
  const applyDispo = useCallback(async (targets: RealtimeAlert[], next: TriageStatus) => {
    setMarks((cur) => ({ ...cur, ...Object.fromEntries(targets.map((a) => [a.alert_id, markNow(next, a.starts_at)])) }))
    const results = await Promise.all(targets.map((a) => alertStatus.saveStatus(a.alert_id, next, a.starts_at)))
    const denied = targets.filter((_, i) => results[i] === 'denied')
    const marked = targets.filter((_, i) => results[i] !== 'denied')
    if (denied.length > 0) {
      setMarks((cur) => {
        const m = { ...cur }
        for (const a of denied) {
          if (marks[a.alert_id]) m[a.alert_id] = marks[a.alert_id]
          else delete m[a.alert_id]
        }
        return m
      })
      toast.error(translate(commonCopy, 'statusDenied'))
    }
    if (next !== 'open' && marked.length > 0) {
      void alertsApi.ack(marked.map((a) => a.alert_id)).catch(() => {}) // MTTA: first action counts
    }
    setDispoWarn(results.includes('local') ? syncWarning(translate(alertsCopy, 'syncScopeStatus')) : null)
    return marked
  }, [marks])

  const markDispo = useCallback(async (targets: RealtimeAlert[], next: TriageStatus) => {
    if (targets.length === 0) return false
    setPicked(new Map())
    const before = new Map(targets.map((a) => [a.alert_id, statusOf(a)]))
    const marked = await applyDispo(targets, next)
    if (marked.length === 0) return false
    toast(t('markedToast', { n: marked.length, status: statusLabel(next) }), {
      duration: UNDO_MS,
      action: {
        label: t('undo'),
        onClick: () => {
          for (const s of new Set(before.values())) {
            void applyDispo(marked.filter((a) => before.get(a.alert_id) === s), s)
          }
        },
      },
    })
    return true
  }, [applyDispo, statusOf, t])

  const items = useMemo(() => buildDisplayItems(visibleAlerts, grouped, expanded), [visibleAlerts, grouped, expanded])
  const virt = useVirtualizer({
    count: items.length,
    getScrollElement: () => feed.scrollRef.current,
    estimateSize: () => ROW_EST,
    overscan: OVERSCAN,
  })
  const virtualItems = virt.getVirtualItems()
  useEffect(() => {
    const last = virtualItems[virtualItems.length - 1]
    if (last && last.index >= items.length - 1) loadMore()
  }, [virtualItems, items.length, loadMore])
  useEffect(() => {
    if (items.length === 0 && alerts.length > 0 && hasMore && !loading && !loadingMore) loadMore()
  }, [items.length, alerts.length, hasMore, loading, loadingMore, loadMore])

  const togglePick = useCallback((a: RealtimeAlert) => {
    setPicked((cur) => {
      const next = new Map(cur)
      if (!next.delete(a.alert_id)) next.set(a.alert_id, a)
      return next
    })
  }, [])
  const toggleGroup = useCallback((key: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  function persistViews(next: SavedView[]) {
    setViews(next)
    try {
      localStorage.setItem(VIEWS_KEY, JSON.stringify(next))
    } catch {
      /* localStorage disabled — won't persist, OK */
    }
  }
  function saveCurrentView() {
    const name = viewName.trim()
    if (!name) return
    persistViews([...views.filter((v) => v.name !== name), { name, severity, state, q, timeRange }])
    setViewName('')
  }
  function clearFilters() {
    setSeverity('')
    setState('open')
    setQInput('')
    setQ('')
    setTimeRange('')
  }
  function applyView(v: SavedView) {
    setSeverity(v.severity)
    setState(v.state)
    setQInput(v.q)
    setQ(v.q)
    setTimeRange(v.timeRange)
  }

  const rowProps = (a: RealtimeAlert) => ({
    onClick: () => setSelected(a),
    status: statusOf(a),
    onStatus: (s: TriageStatus) => void markDispo([a], s),
    checked: picked.has(a.alert_id),
    onCheck: () => togglePick(a),
  })

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} actions={<ConnectionPill connected={connected} sync={sync} />} />

      <section aria-label={t('secSummary')}>
        <SummaryCards cards={summaryCards} />
      </section>

      <section aria-label={t('secOverview')} className="grid min-w-0 auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
        <TrendCard
          className="h-full min-w-0 @4xl:col-span-2"
          title={t('chartRate')}
          tabs={OVERVIEW_RANGES.map((r) => ({ value: r.value, label: t(r.label) }))}
          activeTab={overviewRange}
          onTabChange={setOverviewRange}
          stats={overviewStats}
          points={ratePoints}
          valueLabel={t('unitAlerts')}
          empty={statsError ? t('statsError', { err: statsError }) : t('noAlertsInWindow')}
        />
        <MixDonut
          className="h-full"
          title={t('severityMix')}
          centerLabel={t('centerAlerts')}
          slices={sevSlices.filter((s) => s.count > 0)}
          emptyText={statsError ? t('statsErrorDonut') : t('noAlertsInWindow')}
        />
      </section>

      {error && <BlockError message={error} />}
      {!feed.history && <p className="text-12 text-warning">{t('noHistory')}</p>}

      <section aria-label={t('secFeed')}>
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader className="flex-row items-center justify-between gap-3">
            <div className="flex flex-col gap-px">
              <FrameTitle className="text-balance">{t('feedTitle')}</FrameTitle>
              <FrameDescription className="text-xs text-pretty">{t('countAlerts', { n: alerts.length })}</FrameDescription>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {/* 开 / 关只靠按钮填色区分，读屏和自动化拿不到 —— 状态放进 aria-pressed。
                  暂停键不需要：它的文字本身就在「暂停 / 继续」之间切。 */}
              <Button variant={grouped ? 'default' : 'outline'} className="rounded-full" size="sm"
                aria-pressed={grouped} onClick={() => setGrouped((g) => !g)}>
                <HugeiconsIcon icon={Layers01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('group')}
              </Button>
              <Button variant="outline" size="sm" onClick={() => setManualPaused((p) => !p)}
                title={manualPaused ? t('paused') : !atTop ? t('pausedOffTop') : t('live')}>
                <HugeiconsIcon icon={manualPaused ? PlayIcon : PauseIcon} strokeWidth={2} className="size-3.5" />
                {manualPaused ? t('resume') : t('pause')}
              </Button>
            </div>
          </FrameHeader>
          <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
            <FilterBar
              severity={severity} onSeverity={setSeverity}
              state={state} onState={setState}
              qInput={qInput} onQInput={setQInput}
              timeRange={timeRange} onTimeRange={setTimeRange}
              views={views} viewName={viewName} onViewName={setViewName}
              onSaveView={saveCurrentView} onApplyView={applyView}
              onDeleteView={(name) => persistViews(views.filter((v) => v.name !== name))}
            />

            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <Label className="cursor-pointer text-xs font-normal text-muted-foreground">
                <Checkbox checked={showHandled} onCheckedChange={() => setShowHandled((v) => !v)} />
                {/* 隐藏了几条直接写在开关上，不再另起一句「已隐藏 n 条」。 */}
                {closedCount > 0 && !showHandled ? t('showClosedCount', { n: closedCount }) : t('showClosed')}
              </Label>
              {picked.size > 0 && (
                <span className="ml-auto inline-flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs">{t('picked', { n: picked.size })}</span>
                  <GatedButton variant="outline" size="sm" onClick={() => void markDispo([...picked.values()], 'handled')}>{t('markHandled')}</GatedButton>
                  <GatedButton variant="outline" size="sm" onClick={() => void markDispo([...picked.values()], 'fp')}>{t('markFp')}</GatedButton>
                  <GatedButton variant="outline" size="sm" onClick={() => void markDispo([...picked.values()], 'open')}>{t('markOpen')}</GatedButton>
                  <Button variant="ghost" size="sm" onClick={() => setPicked(new Map())}>{t('clearSelection')}</Button>
                </span>
              )}
            </div>
            {dispoWarn && <p className="text-xs text-destructive">{dispoWarn}</p>}

            {loading ? (
              <BlockLoading className="py-12 text-13" />
            ) : items.length === 0 ? (
              alerts.length > 0 ? (
                <div className="py-10 text-center text-13 leading-[1.7] text-muted-foreground">
                  {t('allClosed', { n: alerts.length })}
                  <div className="pt-2">
                    <button type="button" onClick={() => setShowHandled(true)} className="text-12 text-link hover:underline">
                      {t('showClosed')}
                    </button>
                  </div>
                </div>
              ) : (
                filtersActive ? (
                  /* 筛着东西时空了，下一步是放宽筛选，不是去查 Alertmanager 配置。 */
                  <div className="py-10 text-center text-13 leading-[1.7] text-muted-foreground">
                    {t('noAlertsFiltered')}
                    <div className="pt-2">
                      <button type="button" onClick={clearFilters} className="text-12 text-link hover:underline">
                        {t('clearFilters')}
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className="py-10 text-center text-13 leading-[1.7] text-muted-foreground">{t('noAlertsYet')}</p>
                )
              )
            ) : (
              <div className="relative">
                {buffer.length > 0 && (
                  <button
                    type="button"
                    onClick={feed.flushBuffer}
                    className="absolute left-1/2 top-2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-foreground px-3 py-1 text-12 font-medium text-primary-foreground [box-shadow:var(--shadow-ring)] transition-all hover:opacity-90 active:scale-[0.98]"
                  >
                    <HugeiconsIcon icon={ArrowUp01Icon} strokeWidth={2} className="size-3.5" />
                    {t('newAlerts', { n: buffer.length })}
                  </button>
                )}
                <div ref={feed.scrollRef} onScroll={feed.handleScroll}
                  className="max-h-[calc(100vh-360px)] min-h-[360px] overflow-y-auto p-1">
                  <div style={{ height: `${virt.getTotalSize()}px`, width: '100%', position: 'relative' }}>
                    {virtualItems.map((vi) => {
                      const item = items[vi.index]
                      return (
                        <div key={item.id} data-index={vi.index} ref={virt.measureElement}
                          style={{ position: 'absolute', top: 0, left: 0, width: '100%', transform: `translateY(${vi.start}px)`, paddingBottom: 6 }}>
                          {item.kind === 'group' ? (
                            <AlertRow alert={item.head} count={item.count} expanded={item.expanded}
                              onToggle={() => toggleGroup(item.groupKey)} {...rowProps(item.head)} />
                          ) : (
                            <AlertRow alert={item.alert} child={item.child} {...rowProps(item.alert)} />
                          )}
                        </div>
                      )
                    })}
                  </div>
                  {(loadingMore || !hasMore) && (
                    <div className="py-3 text-center text-12 text-muted-foreground">
                      {loadingMore ? (
                        <span className="inline-flex items-center gap-1.5">
                          <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" /> {c('loading')}…
                        </span>
                      ) : t('noMore')}
                    </div>
                  )}
                </div>
              </div>
            )}
          </FramePanel>
        </Frame>
      </section>

      <SyncStatusLine st={sync} />

      {selected && (
        <AlertDetailSheet
          alert={selected}
          onClose={() => setSelected(null)}
          onInvestigate={(a) => {
            setInvestigate(a)
            setSelected(null)
          }}
          onSilence={(a) => { setSilencing(a); setSelected(null) }}
          onSendToTriage={(a) => {
            setHandoff('triage', {
              alerts: [a as unknown as Record<string, unknown>],
              sourceNote: t('triageSourceNote', { name: a.alertname }),
            })
            void navigate({ to: '/triage' })
          }}
        />
      )}

      {silencing && (
        <SilenceDialog
          open
          onOpenChange={(v) => !v && setSilencing(null)}
          fingerprint={silencing.fingerprint}
          alertName={`${silencing.alertname} · ${silencing.subject_value ?? ''}`}
          onCreated={() => {
            const fp = silencing.fingerprint
            feed.setAlerts((prev) => applyLiveEvent(prev, { alert_id: fp, state: 'suppressed' }).list)
          }}
        />
      )}

      <InvestigationDialog
        open={!!investigate}
        onOpenChange={(v) => !v && setInvestigate(null)}
        alert={investigate ? alertToDoc(investigate) : null}
        index=""
        windowMinutes={30}
        dispo={investigate ? statusOf(investigate) : null}
        onDispoChange={(s) => (investigate ? markDispo([investigate], s) : Promise.resolve(false))}
      />
    </div>
  )
}

function FilterBar({
  severity, onSeverity, state, onState, qInput, onQInput, timeRange, onTimeRange,
  views, viewName, onViewName, onSaveView, onApplyView, onDeleteView,
}: {
  severity: string
  onSeverity: (v: string) => void
  state: string
  onState: (v: string) => void
  qInput: string
  onQInput: (v: string) => void
  timeRange: string
  onTimeRange: (v: string) => void
  views: SavedView[]
  viewName: string
  onViewName: (v: string) => void
  onSaveView: () => void
  onApplyView: (v: SavedView) => void
  onDeleteView: (name: string) => void
}) {
  const t = useT(alertsCopy)
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
      <span className="flex items-center gap-2 text-13 text-fg-muted">
        {t('filterSeverity')}
        <Select value={severity} onValueChange={(v) => onSeverity(v ?? '')}>
          <SelectTrigger aria-label={t('filterSeverity')} className="text-13">
            <SelectValue>{(v: string | null) => (v ? severityLabel(v) : t('filterAll'))}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="">{t('filterAll')}</SelectItem>
            {SEVERITIES.map((s) => <SelectItem key={s} value={s}>{severityLabel(s)}</SelectItem>)}
          </SelectContent>
        </Select>
      </span>
      <span className="flex items-center gap-2 text-13 text-fg-muted">
        {t('filterState')}
        <Select value={state} onValueChange={(v) => onState(v ?? '')}>
          <SelectTrigger aria-label={t('filterState')} className="text-13">
            <SelectValue>{(v: string | null) => t(STATES.find((s) => s.value === (v ?? ''))?.key ?? 'filterAll')}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {STATES.map((s) => <SelectItem key={s.value || 'all'} value={s.value}>{t(s.key)}</SelectItem>)}
          </SelectContent>
        </Select>
      </span>

      <InputGroup className="h-8 w-[220px]">
        <InputGroupAddon align="inline-start">
          <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-4 text-muted-foreground" aria-hidden="true" />
        </InputGroupAddon>
        <InputGroupInput value={qInput} onChange={(e) => onQInput(e.target.value)}
          placeholder={t('searchPlaceholder')} aria-label={t('searchPlaceholder')} className="text-13" />
        {qInput.length > 0 && (
          <InputGroupAddon align="inline-end">
            <InputGroupButton size="icon-xs" aria-label={t('clearSearch')} onClick={() => onQInput('')}>
              <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
            </InputGroupButton>
          </InputGroupAddon>
        )}
      </InputGroup>

      <TimeRangePicker value={parseRange(timeRange)} onChange={(v) => onTimeRange(serializeRange(v))}
        presets={ALERT_PRESETS} className="h-8" />

      {/* 保存的视图是常用但不是每次都用的东西：原来药丸 + 名字框 + 保存按钮常驻在
          筛选栏里，占掉半行。收进一个「视图」按钮，点开再选 / 存 / 删。 */}
      <Popover>
        <PopoverTrigger render={<Button variant="outline" size="sm" />}>
          <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
          {t('views')}{views.length > 0 ? ` · ${views.length}` : ''}
        </PopoverTrigger>
        <PopoverContent align="end" className="flex w-64 flex-col gap-3">
          {views.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {views.map((v) => (
                <li key={v.name} className="pill pill-gray inline-flex items-center gap-1">
                  <button type="button" onClick={() => onApplyView(v)} className="cursor-pointer">{v.name}</button>
                  <button type="button" onClick={() => onDeleteView(v.name)} aria-label={t('deleteView', { name: v.name })}
                    className="cursor-pointer text-muted-foreground hover:text-foreground">
                    <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-center gap-2">
            <Input value={viewName} onChange={(e) => onViewName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onSaveView()}
              placeholder={t('viewNamePlaceholder')} aria-label={t('viewNamePlaceholder')} className="h-8 min-w-0 flex-1 text-13" />
            <Button variant="outline" size="sm" onClick={onSaveView} disabled={!viewName.trim()}>{t('saveView')}</Button>
          </div>
        </PopoverContent>
      </Popover>
    </div>
  )
}

function ConnectionPill({ connected, sync }: { connected: boolean; sync: AlertSyncStatus | null }) {
  const t = useT(alertsCopy)
  const syncBits = sync?.configured
    ? [
        t('syncTitle') + ' ' + t('syncEvery', { n: sync.interval_s }),
        sync.last_ok ? t('syncLastOk', { ts: formatTs(new Date(sync.last_ok * 1000).toISOString()) }) : null,
      ].filter(Boolean)
    : []
  const title = [connected ? t('sseConnected') : t('sseDisconnected'), ...syncBits].join(' · ')
  return (
    <Pill tone={connected ? 'sev-info' : 'sev-medium'} title={title}>
      <HugeiconsIcon icon={connected ? RadioIcon : WifiDisconnected01Icon} strokeWidth={2} className="size-3.5" />
      {connected ? t('liveShort') : t('reconnecting')}
    </Pill>
  )
}

const AlertRow = memo(function AlertRow({
  alert, onClick, count, expanded, onToggle, child, status = 'open', onStatus, checked, onCheck,
}: {
  alert: RealtimeAlert
  onClick: () => void
  count?: number
  expanded?: boolean
  onToggle?: () => void
  child?: boolean
  status?: TriageStatus
  onStatus?: (s: TriageStatus) => void
  checked?: boolean
  onCheck?: () => void
}) {
  const sev = alert.severity === 'critical' ? 'critical' : 'warning'
  const isGroup = count !== undefined
  const summary = annotationText(alert, 'summary', useLang())
  /* 行原来是 div role=button，里面又套了复选框、展开键和处置下拉 —— 按钮里不能
     再有可交互控件，读屏会把整行念成一个按钮、里面的控件失联。现在行本身是普通
     容器（鼠标点空白处照样打开详情），告警名是那颗真正的按钮，键盘从它进详情。
     data-testid / data-status / data-state 给测试和自动化一个稳定抓手。 */
  return (
    <div
      data-testid="alert-row"
      data-status={status}
      data-state={alert.state}
      onClick={onClick}
      className={cn(
        'flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2 [box-shadow:var(--shadow-ring-light)] transition-shadow hover:[box-shadow:var(--shadow-ring)] has-[[data-row-open]:focus-visible]:[box-shadow:var(--shadow-focus)]',
        child && 'ml-6 bg-accent',
        (status !== 'open' || alert.state === 'resolved') && 'opacity-60',
      )}
    >
      {onCheck && (
        <Checkbox checked={!!checked} onClick={(e) => e.stopPropagation()} onCheckedChange={onCheck}
          aria-label={translate(alertsCopy, 'selectAlert')}
          className="shrink-0 cursor-pointer data-checked:border-info data-checked:bg-info" />
      )}
      {isGroup && (
        <button type="button" onClick={(e) => { e.stopPropagation(); onToggle?.() }}
          aria-label={translate(alertsCopy, expanded ? 'collapseGroup' : 'expandGroup')}
          className="-ml-1 shrink-0 cursor-pointer rounded p-0.5 hover:bg-accent">
          <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2}
            className={cn('size-4 text-muted-foreground transition-transform', expanded && 'rotate-90')} />
        </button>
      )}
      <Pill tone={SEV_TONE[sev]}>{severityLabel(sev)}</Pill>
      <button type="button" data-row-open
        onClick={(e) => { e.stopPropagation(); onClick() }}
        className="shrink-0 cursor-pointer rounded-sm text-left text-14 font-medium text-foreground outline-none">
        {alert.alertname}
      </button>
      {alert.subject_value && <code className="shrink-0 font-mono text-12 text-fg-muted">{alert.subject_value}</code>}
      {summary && (
        <span className="min-w-0 flex-1 truncate text-12 text-muted-foreground" title={summary}>{summary}</span>
      )}
      <span className="ml-auto flex shrink-0 items-center gap-2">
        {isGroup && <Pill tone="gray">×{count}</Pill>}
        {onStatus && (
          <StatusSelect status={status} onStatus={onStatus} label={translate(alertsCopy, 'dispoAria')}
            className="h-6! w-24 px-1.5 text-11" />
        )}
        <Pill tone={STATE_TONE[alert.state] ?? 'gray'}>
          {STATE_KEY[alert.state] ? translate(alertsCopy, STATE_KEY[alert.state]) : alert.state}
        </Pill>
        <span className="font-mono text-11 text-muted-foreground">{formatTs(alert['@timestamp'])}</span>
      </span>
    </div>
  )
})

function useSyncStatus(): AlertSyncStatus | null {
  const [st, setSt] = useState<AlertSyncStatus | null>(null)
  useEffect(() => {
    let live = true
    const load = () => void api.alertSyncStatus().then((s) => live && setSt(s)).catch(() => {})
    load()
    const id = window.setInterval(load, STATS_REFRESH_MS)
    return () => { live = false; window.clearInterval(id) }
  }, [])
  return st
}

/* 拉取状态：正常时什么都不画（间隔、上次成功收进页头连接药丸的悬停里），
   只有没配 Alertmanager 或最近一次拉取失败时才冒出来。没有历史库那一档由
   告警流上方那句 `noHistory` 说，不在这里再说一遍。 */
function SyncStatusLine({ st }: { st: AlertSyncStatus | null }) {
  const t = useT(alertsCopy)
  if (!st || (st.configured && !st.last_error)) return null
  return (
    <div role="status" className="flex flex-wrap items-center gap-1.5 text-12 text-muted-foreground">
      <span>{t('syncTitle')}</span>
      {!st.configured && <Pill tone="gray">{t('syncNotConfigured')}</Pill>}
      {st.last_error && <Pill tone="sev-medium" title={st.last_error}>{t('syncError')}</Pill>}
    </div>
  )
}

/* ---------------- 告警详情 ---------------- */

function AlertDetailSheet({
  alert, onClose, onInvestigate, onSilence, onSendToTriage,
}: {
  alert: RealtimeAlert
  onClose: () => void
  onInvestigate: (a: RealtimeAlert) => void
  onSilence: (a: RealtimeAlert) => void
  onSendToTriage: (a: RealtimeAlert) => void
}) {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  const [detail, setDetail] = useState<RealtimeAlert>(alert)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let alive = true
    api.alertDetail(alert.alert_id).then((d) => alive && setDetail(d)).catch(() => {})
    return () => { alive = false }
  }, [alert.alert_id])

  const sev = detail.severity === 'critical' ? 'critical' : 'warning'
  const ann = detail.annotations ?? {}
  const lang = useLang()
  const rows: Array<{ label: string; value: string | null | undefined; isTime?: boolean; copy?: boolean }> = [
    { label: t('rowSummary'), value: annotationText(detail, 'summary', lang) },
    { label: t('rowDescription'), value: annotationText(detail, 'description', lang) },
    { label: t('rowDevice'), value: detail.subject_value },
    { label: t('rowState'), value: STATE_KEY[detail.state] ? t(STATE_KEY[detail.state]) : detail.state },
    { label: t('rowStarts'), value: detail.starts_at, isTime: true },
    { label: t('rowResolved'), value: detail.resolved_at ?? detail.ends_at, isTime: true },
    { label: t('rowSilencedBy'), value: (detail.silenced_by ?? []).join(', ') || null },
    { label: t('rowFingerprint'), value: detail.fingerprint, copy: true },
  ]
  const labels = Object.entries(detail.labels ?? {}).sort(([a], [b]) => a.localeCompare(b))

  async function copyFp() {
    try {
      await navigator.clipboard.writeText(detail.fingerprint)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // clipboard blocked (insecure ctx) — nothing to surface
    }
  }

  return (
    <Sheet open onOpenChange={(v) => !v && onClose()}>
      <SheetContent side="right" variant="inset" className="flex flex-col gap-0 p-0">
        <SheetHeader className="flex-row items-start justify-between gap-4 border-b px-6 pt-5 pb-4 pr-14">
          <SheetTitle className="min-w-0 text-base font-semibold">{detail.alertname}</SheetTitle>
          <Pill tone={SEV_TONE[sev]}>{severityLabel(sev)}</Pill>
        </SheetHeader>
        <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-auto px-6 py-5">
          <dl className="grid grid-cols-[minmax(0,120px)_1fr] gap-x-4 gap-y-2">
            {rows.filter((r) => r.value).map((r) => (
              <div key={r.label} className="contents">
                <dt className="text-11 text-muted-foreground">{r.label}</dt>
                <dd className="flex items-start gap-1.5 break-all text-13 text-foreground">
                  <span className="min-w-0">{r.isTime ? formatTs(r.value) : r.value}</span>
                  {/* 复制指纹原来是底栏第六个按钮；放回它要复制的那一行旁边。 */}
                  {r.copy && (
                    <Button variant="ghost" size="icon-xs" className="-my-0.5 shrink-0" onClick={copyFp}
                      aria-label={copied ? c('copied') : t('copyFingerprint')}>
                      <HugeiconsIcon icon={copied ? CheckIcon : CopyIcon} strokeWidth={2} aria-hidden="true"
                        className={cn('size-3.5', copied && 'text-success')} />
                    </Button>
                  )}
                </dd>
              </div>
            ))}
            {ann.runbook_url && (
              <div className="contents">
                <dt className="text-11 text-muted-foreground">{t('rowRunbook')}</dt>
                <dd className="text-13">
                  {httpUrl(ann.runbook_url)
                    ? <a href={httpUrl(ann.runbook_url)} target="_blank" rel="noopener noreferrer" className="text-link hover:underline">{ann.runbook_url}</a>
                    : ann.runbook_url}
                </dd>
              </div>
            )}
          </dl>

          {detail.expr && (
            <div className="flex flex-col gap-1.5">
              <span className="text-11 text-muted-foreground">{t('rowExpr')}</span>
              <pre className="overflow-auto rounded-lg bg-accent p-3 font-mono text-11 leading-[1.5] [box-shadow:var(--shadow-ring-light)]">{detail.expr}</pre>
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <span className="text-11 text-muted-foreground">{t('rowLabels')}</span>
            <div className="flex flex-wrap gap-1.5">
              {labels.map(([k, v]) => (
                <code key={k} className="rounded-full bg-accent px-2 py-0.5 font-mono text-11 [box-shadow:var(--shadow-ring-light)]">
                  {k}=<span className="text-code-blue">{v}</span>
                </code>
              ))}
            </div>
          </div>
        </div>
        <SheetFooter className="flex-row flex-wrap items-center gap-2">
          <div className="mr-auto flex min-w-0 flex-wrap items-center gap-2">
            <Button variant="default" className="rounded-full" size="sm" onClick={() => onInvestigate(detail)} title={t('investigateTitle')}>
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" /> {t('investigate')}
            </Button>
            <ThinkingToggle />
            <Button variant="outline" className="rounded-full" size="sm" onClick={() => onSendToTriage(detail)} title={t('sendToTriageTitle')}>
              <HugeiconsIcon icon={ListChecksIcon} strokeWidth={2} className="size-3.5" /> {t('sendToTriage')}
            </Button>
            {detail.state !== 'resolved' && (
              <GatedButton variant="outline" className="rounded-full" size="sm" onClick={() => onSilence(detail)} title={t('silenceTitle')}>
                <HugeiconsIcon icon={NotificationOff01Icon} strokeWidth={2} className="size-3.5" /> {t('silence')}
              </GatedButton>
            )}
          </div>
          <span title={detail.grafana_url ? undefined : t('grafanaUnavailable')} className="inline-flex">
            <Button variant="outline" size="sm" disabled={!detail.grafana_url}
              onClick={() => detail.grafana_url && window.open(detail.grafana_url, '_blank', 'noopener,noreferrer')}>
              <HugeiconsIcon icon={ExternalLinkIcon} strokeWidth={2} className="size-3.5" /> {t('openGrafana')}
            </Button>
          </span>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}
