// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, ChevronRightIcon, Download01Icon, HistoryIcon, LightbulbIcon, SaveIcon, ShieldAlertIcon, SparklesIcon,
  TriangleAlertIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api, type ApiError, type TriageCluster, type TriageDevice, type TriageResult } from '@/lib/api'
import { alertsApi, clusterMatchers } from '@/lib/alertsApi'
import { NoisePanel } from '@/components/network/NoisePanel'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { useThinking } from '@/hooks/useThinking'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { ClusterQueue } from '@/components/triage/ClusterQueue'
import { StatCards, type StatCard } from '@/components/shared/stat-cards'
import { PageHeader } from '@/components/shell/page-header'
import { SilenceDialog } from '@/components/alerts/SilenceDialog'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Skeleton } from '@/components/ui/skeleton'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { downloadCsv, escapeCell } from '@/lib/csv'
import { formatTs } from '@/lib/alertsFeed'
import { takeHandoff } from '@/lib/handoff'
import {
  getStatusLocal, loadStatuses, markNow, probeSync, saveStatus, statusFor, statusLabel, STATUS_ORDER,
  type Marks, type TriageStatus,
} from '@/lib/triageStatus'
import { translate, useT, uiLocale } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'
import { triageCopy } from '@/locales/triage'
import { classifyError } from '@/lib/errorHelp'
import { syncWarning } from '@/lib/syncHealth'
import { cn } from '@/lib/utils'
import { severityLabel } from '@/lib/severity'

/* Base UI 的 Select 不能拿空串当值，所以「全部」用哨兵。 */
const ALL = '__all__'
const SEVERITIES = ['critical', 'warning'] as const
const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-destructive)',
  warning: 'var(--color-warning)',
}

function normSev(s: string): 'critical' | 'warning' {
  return s === 'critical' ? 'critical' : 'warning'
}

/** 送去调查的告警：这个聚类的告警名 + 第一台设备（及其上下文标签）。 */
function clusterToAlert(c: TriageCluster): Record<string, unknown> {
  const subject: TriageDevice = c.subjects[0] ?? { instance: c.subject_value }
  const { instance, first_seen: subjectStart, ...ctx } = subject
  // 调查按 startsAt 定告警窗口和故障前回看区间；不给的话两者都从「现在」往回算。
  // 用被调查那台设备自己的开始时间 —— 聚类的 first_seen 可能是别的设备几天前的告警。
  // 旧记录没有逐台时间：只有一台设备时聚类时间就是它的，多台时宁可不给。
  const startsAt = subjectStart ?? (c.subject_count <= 1 ? c.first_seen : null)
  return {
    alertname: c.alertname,
    instance,
    severity: c.severity,
    ...Object.fromEntries(Object.entries(ctx).filter(([, v]) => typeof v === 'string')),
    annotations: { summary: c.summary },
    ...(startsAt ? { startsAt } : {}),
    '@timestamp': c.last_seen,
  }
}

export function TriagePage() {
  const t = useT(triageCopy)
  const [handoffAlerts, setHandoffAlerts] = useState<Record<string, unknown>[]>([])
  const [handoffNote, setHandoffNote] = useState<string | null>(null)
  const [includeSilenced, setIncludeSilenced] = useState(false)
  const [maxAlerts, setMaxAlerts] = useState(500)
  const [maxClustersToLlm, setMaxClustersToLlm] = useState(30)
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [result, setResult] = useState<TriageResult | null>(null)
  const thinking = useThinking()
  const [investigateCluster, setInvestigateCluster] = useState<TriageCluster | null>(null)
  const [silenceCluster, setSilenceCluster] = useState<TriageCluster | null>(null)
  const [marks, setMarks] = useState<Marks | null>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const [syncWarn, setSyncWarn] = useState<string | null>(null)

  const toggleCompare = (id: string) =>
    setCompareIds((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]))

  /* 聚类的 id 只由告警名决定，下次再触发还是它。最近一条告警开始之后才标的才算数。 */
  const statusOf = useCallback(
    (c: TriageCluster) => (marks ? statusFor(marks, c.cluster_id, c.last_seen) : getStatusLocal(c.cluster_id, c.last_seen)),
    [marks],
  )

  /* 处置状态只在这里改。改成「升级」时（之前不是升级）由网关记一笔并推送分诊结论。
     服务端拒绝（403）时退回原样并返回 false，后面的动作都不做。 */
  async function changeClusterStatus(c: TriageCluster, next: TriageStatus): Promise<boolean> {
    const prev = statusOf(c)
    const before = marks?.[c.cluster_id]
    setMarks((m) => ({ ...m, [c.cluster_id]: markNow(next, c.last_seen) }))
    const saved = await saveStatus(c.cluster_id, next, c.last_seen)
    if (saved === 'denied') {
      setMarks((m) => ({ ...m, [c.cluster_id]: before ?? { status: 'open', updatedAt: 0 } }))
      toast.error(translate(commonCopy, 'statusDenied'), { id: 'status-denied' })
      return false
    }
    setSyncWarn(saved === 'saved' ? null : syncWarning(t('syncScopeStatus')))
    if (next !== 'open') void alertsApi.ack(c.fingerprints).catch(() => {}) // MTTA
    if (next === 'escalated' && prev !== 'escalated') {
      void api
        .triageEscalate(c as unknown as Record<string, unknown>)
        .then((r) => toast.success(r.dispatched ? t('okEscalatedPushed', { n: r.dispatched }) : t('okEscalated')))
        .catch((e) => setSyncWarn(t('errEscalate', { err: e instanceof Error ? e.message : '' })))
    }
    return true
  }

  useEffect(() => {
    if (result) {
      void loadStatuses().then(setMarks)
      void probeSync().then((ok) => setSyncWarn(ok ? null : syncWarning(t('syncScopeStatus'))))
    }
  }, [result, t])

  // 实时告警「送去分诊」的交接。
  useEffect(() => {
    const h = takeHandoff('triage')
    if (h && h.alerts.length > 0) {
      setHandoffAlerts(h.alerts)
      setHandoffNote(h.sourceNote ?? t('handoffReceived', { n: h.alerts.length }))
    }
  }, [t])

  async function onSubmit() {
    setErrorMsg(null)
    setResult(null)
    setLoading(true)
    try {
      setResult(await api.triageBatch({
        alerts: handoffAlerts.length > 0 ? handoffAlerts : undefined,
        include_silenced: includeSilenced,
        max_alerts: maxAlerts,
        max_clusters_to_llm: maxClustersToLlm,
        reasoning: thinking,
      }))
    } catch (e) {
      setErrorMsg((e as ApiError).message || t('errRequest'))
    } finally {
      setLoading(false)
    }
  }

  const sortedClusters = useMemo(
    () => (result ? [...result.clusters].sort((a, b) => a.priority_rank - b.priority_rank) : []),
    [result],
  )
  const [sevFilter, setSevFilter] = useState<string>(ALL)
  const [statusFilter, setStatusFilter] = useState<string>(ALL)
  const statuses = useMemo(
    () => Object.fromEntries(sortedClusters.map((c) => [c.cluster_id, statusOf(c)])),
    [sortedClusters, statusOf],
  )
  const visibleClusters = useMemo(
    () => sortedClusters.filter((c) =>
      (sevFilter === ALL || normSev(c.severity) === sevFilter) && (statusFilter === ALL || statusOf(c) === statusFilter)),
    [sevFilter, sortedClusters, statusFilter, statusOf],
  )
  const sevCounts = useMemo(() => {
    const out: Record<string, number> = {}
    for (const c of sortedClusters) out[normSev(c.severity)] = (out[normSev(c.severity)] ?? 0) + 1
    return out
  }, [sortedClusters])
  const sevSlices = useMemo<DonutSlice[]>(
    () => SEVERITIES.map((s) => ({ key: s, name: severityLabel(s), count: sevCounts[s] ?? 0, color: SEV_FILL[s] }))
      .filter((s) => s.count > 0),
    [sevCounts],
  )

  async function onSaveRun() {
    if (!result) return
    const note = window.prompt(t('promptSaveNote'), '') ?? ''
    const runId = `${Date.now()}`
    try {
      await api.statePut('triage_result', runId, { id: runId, created_at: new Date().toISOString(), note, result })
      toast.success(t('okSaved'))
    } catch (e) {
      toast.error(e instanceof Error ? `${t('errSave')}: ${e.message}` : t('errSave'), { duration: Infinity })
    }
  }

  function onExportCsv() {
    if (!result) return
    const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
    downloadCsv(`triage-${ts}.csv`, clustersToCsv(sortedClusters, statuses))
  }

  return (
    <div className="@container flex w-full flex-col gap-5">
      {/* 「历史分诊」原来只在跑完一次之后才出现 —— 想翻旧结果得先跑个新的。放到页头，进页就能点。 */}
      <PageHeader title={t('title')} actions={<PastRuns onLoad={(run) => setResult(run.result)} />} />

      <section aria-label={t('secSubmit')}>
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader>
            <FrameTitle>{t('cardSubmitTitle')}</FrameTitle>
          </FrameHeader>
          <FramePanel className="flex flex-col gap-4 bg-card shadow-none!">
            {handoffAlerts.length > 0 ? (
              <div className="flex flex-wrap items-center gap-2 rounded-md bg-info-subtle px-3 py-2 text-12 text-badge-fg">
                <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} className="size-3.5 shrink-0" />
                <span>{handoffNote ?? t('handoffReceived', { n: handoffAlerts.length })}</span>
                <Button variant="ghost" size="sm" className="ms-auto h-6 px-2 text-12"
                  onClick={() => { setHandoffAlerts([]); setHandoffNote(null) }}>
                  {t('switchToAm')}
                </Button>
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                <Label className="cursor-pointer text-13 font-normal">
                  <Checkbox checked={includeSilenced} onCheckedChange={(v) => setIncludeSilenced(!!v)} />
                  {t('includeSilenced')}
                </Label>
              </div>
            )}
            {/* 两个上限大多数时候用默认值就行，收进「高级」；被截断时横幅会点名是哪一个。 */}
            <Collapsible>
              <CollapsibleTrigger className="group inline-flex items-center gap-1 rounded-sm text-13 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
                <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} aria-hidden="true"
                  className="size-3.5 transition-transform group-data-[panel-open]:rotate-90" />
                {t('advanced')}
              </CollapsibleTrigger>
              <CollapsibleContent>
                <div className="grid grid-cols-2 gap-4 pt-3">
                  <Field label={t('fieldMaxAlerts')}>
                    <Input type="number" min={1} max={5000} value={maxAlerts}
                      onChange={(e) => setMaxAlerts(clampInt(e.target.value, 1, 5000, 500))} className="tabular-nums" />
                  </Field>
                  <Field label={t('fieldMaxClusters')}>
                    <Input type="number" min={1} max={100} value={maxClustersToLlm}
                      onChange={(e) => setMaxClustersToLlm(clampInt(e.target.value, 1, 100, 30))} className="tabular-nums" />
                  </Field>
                </div>
              </CollapsibleContent>
            </Collapsible>
            <div className="flex items-center gap-3 pt-2">
              <Button variant="default" className="rounded-full" onClick={onSubmit} disabled={loading}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {loading ? t('running') : t('start')}
              </Button>
              <ThinkingToggle />
            </div>
          </FramePanel>
        </Frame>
      </section>

      {errorMsg && <ErrorBanner message={errorMsg} />}
      {loading && <LoadingSkeleton />}

      {result && !loading && (
        <section aria-label={t('secResult')} className="flex w-full min-w-0 flex-col gap-5">
          {!!result.rag_chunks_used && (
            <div className="font-mono text-11 text-info">{t('ragUsed', { n: result.rag_chunks_used })}</div>
          )}
          {result.degraded && (
            <Banner icon={<HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="mt-0.5 size-4 shrink-0 text-destructive" />}>
              {result.degraded_reason || t('degradedFallback')}
            </Banner>
          )}
          {result.truncated && (
            <Banner icon={<HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="mt-0.5 size-4 shrink-0 text-destructive" />}>
              {result.alerts_truncated
                ? t('truncatedAlerts', { got: result.total_alerts, max: result.sampled_alerts })
                : t('truncatedClusters', { n: result.skipped_clusters?.length ?? 0, max: maxClustersToLlm })}
            </Banner>
          )}
          <div className="grid min-w-0 auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
            <div className="min-w-0 @4xl:col-span-2">
              <SummaryStrip result={result} />
            </div>
            <MixDonut className="h-full" title={t('sevMix')} centerLabel={t('centerClusters')}
              slices={sevSlices} emptyText={t('sevMixEmpty')} />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" className="rounded-full" size="sm" onClick={onSaveRun}>
              <HugeiconsIcon icon={SaveIcon} strokeWidth={2} className="size-3.5" />
              {t('saveRun')}
            </Button>
            <Button variant="outline" className="rounded-full" size="sm" onClick={onExportCsv}>
              <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
              {t('exportCsv')}
            </Button>
          </div>
          {syncWarn && (
            <Banner icon={<HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="mt-0.5 size-4 shrink-0 text-destructive" />}>
              {syncWarn}
            </Banner>
          )}
          {/* 条数和两个筛选原来单独占一行、夹在结果和表之间，后面还隔着整网降噪面板；
              筛的就是这张表，所以挂到表自己的卡头上。降噪面板挪到表下面。 */}
          <ClusterQueue
            clusters={visibleClusters}
            statuses={statuses}
            compareIds={compareIds}
            onChangeStatus={(c, s) => void changeClusterStatus(c, s)}
            onToggleCompare={toggleCompare}
            onInvestigate={setInvestigateCluster}
            onSilence={setSilenceCluster}
            emptyText={t('noMatchingClusters')}
            count={visibleClusters.length === sortedClusters.length
              ? t('countAll', { n: sortedClusters.length })
              : t('countFiltered', { shown: visibleClusters.length, total: sortedClusters.length })}
            toolbar={<>
              <Select value={sevFilter} onValueChange={(v) => setSevFilter(String(v))}>
                <SelectTrigger className="h-8! w-36" aria-label={t('filterBySeverity')}>
                  <SelectValue>
                    {(v) => String(v) === ALL
                      ? t('sevAll', { n: sortedClusters.length })
                      : t('sevOption', { name: severityLabel(String(v)), n: sevCounts[String(v)] ?? 0 })}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t('sevAll', { n: sortedClusters.length })}</SelectItem>
                  {SEVERITIES.filter((s) => sevCounts[s]).map((s) => (
                    <SelectItem key={s} value={s}>{t('sevOption', { name: severityLabel(s), n: sevCounts[s] ?? 0 })}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select value={statusFilter} onValueChange={(v) => setStatusFilter(String(v))}>
                <SelectTrigger className="h-8! w-36" aria-label={t('filterByStatus')}>
                  <SelectValue>{(v) => (String(v) === ALL ? t('statusAll') : statusLabel(String(v) as TriageStatus))}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t('statusAll')}</SelectItem>
                  {STATUS_ORDER.map((st) => <SelectItem key={st} value={st}>{statusLabel(st)}</SelectItem>)}
                </SelectContent>
              </Select>
            </>}
          />

          {/* 降噪：网络流的抖动检测 / 重复合并 / 抑制建议（整网）。单个聚类的在详情抽屉里。 */}
          <NoisePanel />
        </section>
      )}

      {compareIds.length >= 1 && (
        <CompareTray
          clusters={sortedClusters.filter((c) => compareIds.includes(c.cluster_id))}
          statuses={statuses}
          onRemove={toggleCompare}
          onClear={() => setCompareIds([])}
          onInvestigate={setInvestigateCluster}
        />
      )}

      {silenceCluster && (
        <SilenceDialog
          open
          onOpenChange={(v) => !v && setSilenceCluster(null)}
          matchers={clusterMatchers(silenceCluster.alertname, silenceCluster.subjects.map((s) => s.instance))}
        />
      )}

      <InvestigationDialog
        open={!!investigateCluster}
        onOpenChange={(v) => { if (!v) setInvestigateCluster(null) }}
        alert={investigateCluster ? clusterToAlert(investigateCluster) : null}
        index=""
        windowMinutes={60}
        dispo={investigateCluster ? statusOf(investigateCluster) : null}
        onDispoChange={(s) => (investigateCluster ? changeClusterStatus(investigateCluster, s) : Promise.resolve(false))}
      />
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-2">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
    </label>
  )
}

function SummaryStrip({ result }: { result: TriageResult }) {
  const t = useT(triageCopy)
  const critical = result.clusters.filter((c) => c.severity === 'critical').length
  const escalate = result.clusters.filter((c) => c.should_escalate).length
  const cards: StatCard[] = [
    {
      label: t('kpiTotalLabel', { n: result.total_clusters }),
      title: t('kpiTotal'),
      value: result.total_alerts.toLocaleString(uiLocale()),
      icon: <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      label: t('kpiScoredLabel', { n: result.total_clusters }),
      title: t('kpiScored'),
      value: result.scored_clusters.toLocaleString(uiLocale()),
      tone: result.truncated || result.degraded ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      label: t('kpiEscalateLabel', { n: escalate }),
      title: t('kpiCritical'),
      value: String(critical),
      tone: critical > 0 ? 'destructive' : undefined,
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
  ]
  return <StatCards cards={cards} />
}

function Banner({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <Alert variant="warning">
      {icon}
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}

function ErrorBanner({ message }: { message: string }) {
  const help = classifyError(message)
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>
        <div className="flex flex-col gap-1">
          <div className="break-words">{message}</div>
          {help.hint && (
            <div className="flex items-start gap-1 text-muted-foreground">
              <HugeiconsIcon icon={LightbulbIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0" />
              <span>{help.hint}</span>
            </div>
          )}
        </div>
      </AlertDescription>
    </Alert>
  )
}

function LoadingSkeleton() {
  const t = useT(triageCopy)
  const [secs, setSecs] = useState(0)
  const rootRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    rootRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const id = setInterval(() => setSecs((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [])
  const slow = secs >= 30
  return (
    <div ref={rootRef} className="reveal flex w-full min-w-0 flex-col gap-3">
      <div role="status" className="flex items-center gap-2 px-1">
        <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5 animate-pulse text-info" />
        <span className={cn('font-mono text-12 tabular-nums', slow ? 'text-destructive' : 'text-muted-foreground')}>
          {t('loadingLine', { secs })}
          {slow ? t('loadingSlowHint') : ''}
        </span>
      </div>
      {[0, 1, 2].map((i) => (
        <Frame key={i} dense spacing="sm">
          <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
            <Skeleton className="h-4 w-2/5 rounded bg-secondary" />
            <Skeleton className="h-3 w-3/4 rounded bg-secondary" />
          </FramePanel>
        </Frame>
      ))}
    </div>
  )
}

function CompareTray({
  clusters, statuses, onRemove, onClear, onInvestigate,
}: {
  clusters: TriageCluster[]
  statuses: Record<string, TriageStatus>
  onRemove: (id: string) => void
  onClear: () => void
  onInvestigate: (c: TriageCluster) => void
}) {
  const t = useT(triageCopy)
  return (
    <section aria-label={t('secCompare')} className="w-full min-w-0">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-mono text-xs text-muted-foreground">{t('compareHeading', { n: clusters.length })}</span>
        <Button variant="ghost" size="sm" onClick={onClear}>{t('clearCompare')}</Button>
      </div>
      <div className="flex gap-3 overflow-x-auto p-1 pb-2">
        {clusters.map((c) => (
          <div key={c.cluster_id} className="flex w-[280px] shrink-0 flex-col gap-2 rounded-xl bg-card p-3 [box-shadow:var(--shadow-ring-light)]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-16 font-semibold tabular-nums text-foreground">#{c.priority_rank} · {severityLabel(normSev(c.severity))}</span>
              <Button variant="ghost" size="sm" onClick={() => onRemove(c.cluster_id)} title={t('removeFromCompare')}>×</Button>
            </div>
            <div className="text-13 font-medium text-foreground">{c.fault_type || c.alertname}</div>
            <code className="block truncate font-mono text-11 text-muted-foreground">
              {c.subjects.map((s) => s.instance).join(', ')}
            </code>
            <div className="font-mono text-11 text-muted-foreground">
              {t('alertsN', { n: c.count })} · {statusLabel(statuses[c.cluster_id] ?? 'open')}
            </div>
            <p className="line-clamp-4 text-12 leading-[1.5] text-fg-strong">{c.recommendation}</p>
            <Button variant="outline" size="sm" className="mt-auto" onClick={() => onInvestigate(c)}>
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
              {t('investigate')}
            </Button>
          </div>
        ))}
      </div>
    </section>
  )
}

function clustersToCsv(clusters: TriageCluster[], statuses: Record<string, TriageStatus>): string {
  const cols = [
    'priority_rank', 'severity', 'alertname', 'fault_type', 'devices', 'count',
    'first_seen', 'last_seen', 'status', 'should_escalate', 'is_likely_fp', 'recommendation',
  ]
  const lines = [cols.join(',')]
  for (const c of clusters) {
    lines.push([
      c.priority_rank, c.severity, c.alertname, c.fault_type, c.subjects.map((s) => s.instance).join(' '),
      c.count, c.first_seen ?? '', c.last_seen ?? '', statuses[c.cluster_id] ?? 'open',
      c.should_escalate, c.is_likely_fp, c.recommendation,
    ].map(escapeCell).join(','))
  }
  return '﻿' + lines.join('\n') + '\n'
}

interface SavedRun {
  id: string
  created_at: string
  note: string
  result: TriageResult
}

function PastRuns({ onLoad }: { onLoad: (r: SavedRun) => void }) {
  const t = useT(triageCopy)
  const c = useT(commonCopy)
  const [open, setOpen] = useState(false)
  const [runs, setRuns] = useState<Array<{ key: string; value: SavedRun }> | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setError(null)
    try {
      const { items } = await api.stateList<SavedRun>('triage_result')
      // 只认新格式（每个聚类有 subjects）：旧的 ES 分诊记录在这页渲染不了。
      setRuns(items.filter((it) => it.value?.result && (it.value.result.clusters ?? []).every((cl) => Array.isArray(cl.subjects))))
    } catch (e) {
      setError(e instanceof Error ? e.message : t('errLoadRuns'))
    }
  }

  return (
    <Popover open={open} onOpenChange={(next) => { setOpen(next); if (next && runs === null) void load() }}>
      <PopoverTrigger render={<Button variant="outline" className="rounded-full" size="sm" />}>
        <HugeiconsIcon icon={HistoryIcon} strokeWidth={2} className="size-3.5" />
        {t('pastRuns')}
      </PopoverTrigger>
      <PopoverContent align="end" sideOffset={6}
        className="max-h-[360px] w-[320px] gap-0 overflow-auto rounded-lg bg-card p-1.5 ring-0 [box-shadow:var(--shadow-pop)]">
        {error ? (
          <div className="px-3 py-4 text-center text-12 text-destructive">
            <div className="mb-2">{t('loadFailed', { err: error })}</div>
            <button type="button" onClick={() => void load()} className="underline underline-offset-2 hover:opacity-80">{c('retry')}</button>
          </div>
        ) : runs === null ? (
          <div className="px-3 py-4 text-center text-12 text-muted-foreground">{c('loading')}…</div>
        ) : runs.length === 0 ? (
          <div className="px-3 py-4 text-center text-12 text-fg-faint">{t('noSavedRuns')}</div>
        ) : runs.map((r) => (
          <button key={r.key} type="button" onClick={() => { onLoad(r.value); setOpen(false) }}
            className="block w-full rounded-md px-2.5 py-2 text-left transition-colors hover:bg-accent">
            <div className="truncate text-13 text-foreground">{r.value.note || t('noNote')}</div>
            <div className="font-mono text-11 text-muted-foreground">
              {formatTs(r.value.created_at)} · {t('clustersN', { n: r.value.result?.total_clusters ?? 0 })}
            </div>
          </button>
        ))}
      </PopoverContent>
    </Popover>
  )
}

function clampInt(raw: string, min: number, max: number, fallback: number): number {
  const n = Number.parseInt(raw, 10)
  if (Number.isNaN(n)) return fallback
  return Math.min(max, Math.max(min, n))
}
