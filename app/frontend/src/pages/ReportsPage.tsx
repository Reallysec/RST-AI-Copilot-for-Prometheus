// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, ChevronDownIcon, ChevronRightIcon, Download01Icon, FileTextIcon, Loading03Icon,
  RefreshCwIcon, RouterIcon, ShieldAlertIcon, SquareLock02Icon, TrendingUpIcon, Wifi01Icon,
} from '@hugeicons/core-free-icons'

import { useGate } from '@/hooks/useGate'
import { openUpgrade, useEntitlements } from '@/lib/entitlements'
import { api, type ApiError, type NotifyConfig } from '@/lib/api'
import type { ArchivedReport, LinkRow, NetworkReport, ReportPeriod } from '@/lib/reportTypes'
import { useT, uiLocale } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { reportsCopy, type ReportsKey } from '@/locales/reports'
import { upgradeCopy } from '@/locales/upgrade'
import { Alert, AlertAction, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { StatCards, type StatCard } from '@/components/shared/stat-cards'
import { PageHeader } from '@/components/shell/page-header'
import { TimeRangePicker } from '@/components/shared/time-range-picker'
import { ScheduleBlock } from '@/components/notify/NotifyConfigPanel'
import { resolveRange, type TimeRange } from '@/lib/timeRangePicker'
import { Button } from '@/components/ui/button'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Pill } from '@/components/ui/Pill'
import { Markdown } from '@/components/markdown'
import { HintTip } from '@/components/hint-tip'
import { cn } from '@/lib/utils'

/*
 * 网络运维报表：日报 / 周报 / 月报 + 自定义区间，全部来自 Prometheus /
 * Alertmanager 和分析记录（后端 report_agg.py）。每次生成都归档，「历史报表」
 * 列出手动和定时两种；定时生成（企业版）的排期存在通知配置里，这里编辑。
 */

const REPORT_PRESETS = ['24h', '7d', '30d']
const PERIOD_PRESET: Record<ReportPeriod, string> = { daily: '24h', weekly: '7d', monthly: '30d' }
const PERIODS: Array<{ key: ReportPeriod; name: ReportsKey }> = [
  { key: 'daily', name: 'periodDaily' },
  { key: 'weekly', name: 'periodWeekly' },
  { key: 'monthly', name: 'periodMonthly' },
]

function pct(v: number | null | undefined, digits = 1): string {
  return v == null ? '—' : `${(v * 100).toFixed(digits)}%`
}

function formatTs(s: string | number | null | undefined): string {
  if (s == null || s === '') return '—'
  const d = typeof s === 'number' ? new Date(s * 1000) : new Date(s)
  return Number.isNaN(d.getTime()) ? String(s) : d.toLocaleString(uiLocale())
}

function download(text: string, name: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export function ReportsPage() {
  const t = useT(reportsCopy)
  const canSchedule = useEntitlements().can('scheduled_reports')
  // 生成会归档一份报表，是写操作：只读账号只能看历史。
  const gate = useGate('write')
  const [period, setPeriod] = useState<ReportPeriod | null>(null)
  const [range, setRange] = useState<TimeRange | null>(null)
  const [data, setData] = useState<NetworkReport | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [historyKey, setHistoryKey] = useState(0)
  // 慢回来的旧请求不能盖掉新选的周期。
  const reqId = useRef(0)

  async function generate(p: ReportPeriod, custom?: TimeRange) {
    if (!gate.allowed) return
    const my = ++reqId.current
    setPeriod(p)
    setRange(custom ?? null)
    setLoading(true)
    setError(null)
    try {
      const r = await api.reportGenerate(p, custom ? resolveRange(custom) : undefined)
      if (my !== reqId.current) return
      setData(r)
      setHistoryKey((k) => k + 1)
    } catch (e) {
      if (my === reqId.current) setError((e as ApiError).message ?? String(e))
    } finally {
      if (my === reqId.current) setLoading(false)
    }
  }

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      {/* 三选一用分段控件。原来是三张大卡（英文键 DAILY + 中文名 + 「过去 24 小时」），
          旁边的时间选择器又把同样三档列了一遍；窗口长度现在由选择器按钮上的标签说明。 */}
      <div className="flex flex-wrap items-center gap-2" title={gate.reason || undefined}>
        <ToggleGroup
          multiple={false}
          variant="outline"
          size="sm"
          aria-label={t('secPeriod')}
          disabled={loading || !gate.allowed}
          value={period && !range ? [period] : []}
          /* 再点已选中的那档，分段控件会给空数组（取消选中）；这里当成「重新生成这一档」，
             和原来的周期卡一样可以重复点。 */
          onValueChange={(v) => {
            const p = (v[0] as ReportPeriod | undefined) ?? (range ? undefined : period)
            if (p) void generate(p)
          }}
        >
          {PERIODS.map((p) => (
            <ToggleGroupItem key={p.key} value={p.key}>{t(p.name)}</ToggleGroupItem>
          ))}
        </ToggleGroup>
        <div className="flex flex-1 flex-wrap items-center justify-end gap-2">
          <TimeRangePicker
            value={range ?? { kind: 'preset', preset: PERIOD_PRESET[period ?? 'daily'] }}
            onChange={(v) => void generate(period ?? 'daily', v)}
            presets={REPORT_PRESETS}
            allowAll={false}
            className="h-8"
          />
          {period && (
            <Button variant="outline" className="rounded-full" size="sm" disabled={loading || !gate.allowed}
              onClick={() => void generate(period, range ?? undefined)}>
              <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className={cn('size-3.5', loading && 'animate-spin')} />
              {t('regenerate')}
            </Button>
          )}
        </div>
      </div>

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {!period && !loading && !error && (
        <Frame dense>
          <FramePanel className="flex flex-col items-center gap-4 bg-card py-14 text-center shadow-none!">
            <HugeiconsIcon icon={FileTextIcon} strokeWidth={2} className="size-6 text-muted-foreground" />
            <p className="max-w-[520px] text-14 text-muted-foreground">{t('emptyPick')}</p>
          </FramePanel>
        </Frame>
      )}
      {loading && (
        <Frame dense>
          <FramePanel className="flex flex-col items-center gap-3 bg-card py-14 text-center shadow-none!">
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-5 animate-spin text-primary" />
            <p className="text-14 text-muted-foreground">{t('generating')}</p>
          </FramePanel>
        </Frame>
      )}
      {!loading && data && <ReportView report={data} />}

      {canSchedule ? <ScheduleSection /> : <ScheduleLocked />}
      <HistorySection refreshKey={historyKey} />
    </div>
  )
}

/* ----- one report ----- */

export function ReportView({ report, archivedId }: { report: NetworkReport | ArchivedReport; archivedId?: number }) {
  const t = useT(reportsCopy)
  const [mdOpen, setMdOpen] = useState(false)
  const tn = useT(networkCopy)
  const s = report.summary
  const id = archivedId ?? (report as NetworkReport).id ?? undefined
  if (!s) return null
  const degraded = report.degraded ?? []
  const peak = s.links.links[0]
  const forecast = s.capacity.method === 'forecast'
  const capacityRisks = forecast
    ? [...s.capacity.links, ...s.capacity.firewalls, ...(s.capacity.devices ?? [])].filter((r) => r.days_to_threshold != null).length
    : null
  const eta = (days?: number | null) => (days == null ? '—' : t('etaDays', { days }))
  const predicted = (r: { predicted?: number | null; insufficient?: boolean }) =>
    r.insufficient ? t('insufficientData') : pct(r.predicted ?? null)
  const cards: StatCard[] = [
    {
      // label 原来和 title 是同一个词，卡上念两遍；改放这一格的补充数据。
      title: t('kpiAlerts'), value: String(s.alerts.total),
      label: t('kpiAlertsHint', { critical: s.alerts.severity.critical, warning: s.alerts.severity.warning }),
      tone: s.alerts.severity.critical > 0 ? 'destructive' : undefined,
      icon: <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiReach'), value: pct(s.availability.avg_reachability, 2),
      label: t('kpiReachHint', { snmp: pct(s.availability.avg_snmp, 2) }),
      icon: <HugeiconsIcon icon={Wifi01Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiPeak'), value: peak ? pct(peak.peak) : '—',
      label: peak ? `${peak.instance} ${peak.ifName}` : '',
      tone: peak && peak.peak >= 0.95 ? 'destructive' : peak && peak.peak >= 0.8 ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={RouterIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiCapacity'),
      value: capacityRisks == null ? '—' : String(capacityRisks),
      label: capacityRisks == null ? t('kpiCapacityLocked') : t('kpiCapacityHint', { days: s.capacity.horizon_days }),
      tone: capacityRisks ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={TrendingUpIcon} strokeWidth={2} aria-hidden="true" />,
    },
  ]
  const name = `network-report-${report.period}-${report.generated_at.slice(0, 10)}`

  return (
    <div className="flex flex-col gap-5">
      {degraded.length > 0 && (
        <Alert variant="warning">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>
            {t('incomplete')} {degraded.map((d) => `${d.label}: ${d.reason}`).join('；')}
          </AlertDescription>
        </Alert>
      )}
      <StatCards cards={cards} />

      <Section title={t('secAlerts')} degraded={s.alerts.degraded}>
        <p className="mb-2 text-13 text-muted-foreground">
          {s.alerts.firing_now
            ? t('firingNow', { critical: s.alerts.firing_now.critical, warning: s.alerts.firing_now.warning })
            : t('firingNowUnknown')}
        </p>
        <Table
          head={[t('colAlert'), t('colCount'), t('colSeverity')]}
          rows={s.alerts.top_alerts.map((r) => [r.alertname, r.count, <SevPill key="s" sev={r.severity} />])}
        />
        {s.alerts.top_devices.length > 0 && (
          <Table
            className="mt-3"
            head={[t('colDevice'), t('colCount')]}
            rows={s.alerts.top_devices.map((r) => [<code key="d">{r.instance}</code>, r.count])}
          />
        )}
      </Section>

      <Section title={t('secLinks')} degraded={s.links.degraded}>
        <Table
          head={[t('colDevice'), t('colInterface'), t('colDesc'), t('colPeak'), t('colAvg')]}
          rows={s.links.links.map((r) => [...ifaceCells(r), pct(r.peak), pct(r.avg)])}
        />
      </Section>

      <Section title={t('secErrors')} degraded={s.errors.degraded}>
        <div className="grid grid-cols-1 gap-4 @3xl:grid-cols-2">
          {(['errors', 'discards'] as const).map((k) => (
            <div key={k}>
              <div className="mb-1 text-13 font-medium">{t(k === 'errors' ? 'errorsTitle' : 'discardsTitle')}</div>
              <Table
                head={[t('colDevice'), t('colInterface'), t('colDesc'), t('colPackets')]}
                rows={s.errors[k].map((r) => [...ifaceCells(r), r.count.toLocaleString(uiLocale())])}
              />
            </div>
          ))}
        </div>
      </Section>

      <Section title={t('secAvailability')} degraded={s.availability.degraded}>
        {s.availability.worst.length === 0 && s.availability.devices > 0 ? (
          <p className="text-13 text-muted-foreground">{t('availabilityAllGood')}</p>
        ) : (
          <Table
            head={[t('colDevice'), t('colReach'), t('colSnmp')]}
            rows={s.availability.worst.map((r) => [<code key="d">{r.instance}</code>, pct(r.reachability, 2), pct(r.snmp, 2)])}
          />
        )}
      </Section>

      {/* 拟合方法是隐含行为，进问号；非预测模式那句「当前利用率排行」只是在复述表头，删了。 */}
      <Section
        title={t('secCapacity')}
        hint={forecast ? t('capacityDescForecast', { days: s.capacity.horizon_days, fit: s.capacity.fit_window_days ?? '—' }) : undefined}
        degraded={s.capacity.degraded}
      >
        {s.capacity.needs_license && <p className="mb-2 text-13 text-muted-foreground">{t('capacityLocked')}</p>}
        <Table
          head={forecast
            ? [t('colDevice'), t('colInterface'), t('colDesc'), t('colNow'), t('colPredicted'), t('colEta')]
            : [t('colDevice'), t('colInterface'), t('colDesc'), t('colNow')]}
          rows={s.capacity.links.map((r) => forecast
            ? [...ifaceCells(r), pct(r.current), predicted(r), eta(r.days_to_threshold)]
            : [...ifaceCells(r), pct(r.current)])}
        />
        {s.capacity.firewalls.length > 0 && (
          <Table
            className="mt-3"
            head={forecast
              ? [t('capacityFirewalls'), t('colNow'), t('colPredicted'), t('colEta')]
              : [t('capacityFirewalls'), t('colNow')]}
            rows={s.capacity.firewalls.map((r) => forecast
              ? [<code key="d">{r.instance}</code>, pct(r.current), predicted(r), eta(r.days_to_threshold)]
              : [<code key="d">{r.instance}</code>, pct(r.current)])}
          />
        )}
        {(s.capacity.devices?.length ?? 0) > 0 && (
          <Table
            className="mt-3"
            head={[t('capacityDevices'), t('colMetric'), t('colNow'), t('colThreshold'), t('colEta')]}
            rows={(s.capacity.devices ?? []).map((r) => [<code key="d">{r.instance}</code>, tn(`capKind_${r.kind}` as NetworkKey), r.current, r.threshold, eta(r.days_to_threshold)])}
          />
        )}
      </Section>

      <Section title={t('secFindings')} degraded={s.findings.degraded}>
        {s.findings.items.length === 0 ? (
          <p className="text-13 text-muted-foreground">{t('noData')}</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {s.findings.items.map((f, i) => (
              <li key={i} className="text-13">
                <span className="font-medium text-foreground">{f.title}</span>
                {f.severity && <span className="ml-2"><SevPill sev={f.severity} /></span>}
                <span className="ml-2 text-11 text-muted-foreground">{formatTs(f.created_at)}</span>
                {f.summary && <p className="mt-0.5 text-muted-foreground">{f.summary}</p>}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title={t('secFullReport')}>
        <div className="mb-3 flex flex-wrap gap-2">
          <Button variant="outline" size="sm" className="rounded-full"
            onClick={() => download(report.markdown ?? '', `${name}.md`, 'text/markdown;charset=utf-8')}>
            <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
            {t('downloadMd')}
          </Button>
          {id != null && (
            <Button variant="outline" size="sm" className="rounded-full"
              render={<a href={api.reportExportUrl(id, 'json')} download />}>
              <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
              {t('downloadJson')}
            </Button>
          )}
        </div>
        {/* 正文是上面所有表格的文字版，默认收起 —— 要看原文的人点开，要带走的人直接下载。 */}
        <Collapsible open={mdOpen} onOpenChange={setMdOpen}>
          <CollapsibleTrigger render={<Button variant="ghost" size="sm" className="group -ms-2" aria-label={`${mdOpen ? t('hide') : t('view')} ${t('secFullReport')}`} />}>
            <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} aria-hidden="true"
              className="size-3.5 transition-transform group-data-[panel-open]:rotate-180" />
            {mdOpen ? t('hide') : t('view')}
          </CollapsibleTrigger>
          <CollapsibleContent>
            <div className="mt-2 max-h-[520px] overflow-auto rounded-lg bg-accent px-4 py-3">
              <Markdown>{report.markdown ?? ''}</Markdown>
            </div>
          </CollapsibleContent>
        </Collapsible>
      </Section>
    </div>
  )
}

function ifaceCells(r: LinkRow): ReactNode[] {
  return [<code key="d">{r.instance}</code>, r.ifName, <span key="a" className="text-muted-foreground">{r.ifAlias || '—'}</span>]
}

function SevPill({ sev }: { sev: string }) {
  const t = useT(reportsCopy)
  return sev === 'critical'
    ? <Pill tone="sev-critical">{t('sevCritical')}</Pill>
    : <Pill tone="sev-medium">{sev === 'warning' ? t('sevWarning') : sev}</Pill>
}

function Section({ title, hint, degraded, children }: { title: string; hint?: string; degraded?: string | null; children: ReactNode }) {
  const t = useT(reportsCopy)
  return (
    <Frame dense className="w-full min-w-0">
      <FrameHeader>
        <FrameTitle className="flex items-center gap-1.5">{title}{hint && <HintTip text={hint} />}</FrameTitle>
      </FrameHeader>
      <FramePanel>
        {degraded ? (
          <p className="text-13 text-destructive">{t('incomplete')} {degraded}</p>
        ) : children}
      </FramePanel>
    </Frame>
  )
}

function Table({ head, rows, className }: { head: string[]; rows: ReactNode[][]; className?: string }) {
  const t = useT(reportsCopy)
  if (rows.length === 0) return <p className={cn('text-13 text-muted-foreground', className)}>{t('noData')}</p>
  return (
    <div className={cn('overflow-x-auto', className)}>
      <table className="w-full border-collapse text-13">
        <thead>
          <tr className="[box-shadow:0_-1px_0_var(--color-line)_inset]">
            {head.map((h) => (
              <th key={h} scope="col" className="px-2 py-1.5 text-left font-mono text-11 font-medium uppercase text-muted-foreground">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="[box-shadow:0_-1px_0_var(--color-line)_inset]">
              {r.map((cell, j) => <td key={j} className="px-2 py-1.5 tabular-nums">{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ----- schedule (stored in the notify config) ----- */

/** 许可不含定时报表：不放表单，只说明这是企业版功能。手动生成和下面的归档不受影响。 */
function ScheduleLocked() {
  const t = useT(reportsCopy)
  const u = useT(upgradeCopy)
  return (
    <Frame dense className="w-full min-w-0">
      <FrameHeader>
        <FrameTitle>{t('secSchedule')}</FrameTitle>
      </FrameHeader>
      <FramePanel>
        <Alert variant="info" role="note">
          <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} aria-hidden="true" />
          <AlertDescription>{t('scheduleLocked')}</AlertDescription>
          <AlertAction>
            <Button variant="outline" size="sm" onClick={() => openUpgrade('scheduled_reports')}>
              {u('aboutEnterprise')}
            </Button>
          </AlertAction>
        </Alert>
      </FramePanel>
    </Frame>
  )
}

function ScheduleSection() {
  const t = useT(reportsCopy)
  const [open, setOpen] = useState(false)
  const [config, setConfig] = useState<NotifyConfig | null>(null)
  useEffect(() => {
    let alive = true
    api.notifyConfig().then((c) => alive && setConfig(c)).catch(() => undefined)
    return () => { alive = false }
  }, [])
  return (
    // 定时推送是一次性的配置，不是每次来这页要做的事：默认收起，标题行本身就是开关。
    <Collapsible open={open} onOpenChange={setOpen} render={<Frame dense className="w-full min-w-0" />}>
      <FrameHeader className="flex-row items-center justify-between gap-3">
        <FrameTitle className="flex items-center gap-1.5">{t('secSchedule')}<HintTip text={t('scheduleDesc')} /></FrameTitle>
        <CollapsibleTrigger render={<Button variant="ghost" size="sm" className="group" aria-label={`${open ? t('hide') : t('view')} ${t('secSchedule')}`} />}>
          <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} aria-hidden="true"
            className="size-3.5 transition-transform group-data-[panel-open]:rotate-180" />
          {open ? t('hide') : t('view')}
        </CollapsibleTrigger>
      </FrameHeader>
      <CollapsibleContent>
        <FramePanel>
          {config && <ScheduleBlock config={config} onSaved={setConfig} />}
        </FramePanel>
      </CollapsibleContent>
    </Collapsible>
  )
}

/* ----- history ----- */

function HistorySection({ refreshKey }: { refreshKey: number }) {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  const [items, setItems] = useState<ArchivedReport[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [open, setOpen] = useState<ArchivedReport | null>(null)

  useEffect(() => {
    let alive = true
    api.reportsHistory({ limit: 30 })
      .then((r) => alive && setItems(r.reports))
      .catch((e: ApiError) => alive && setErr(e.message || t('loadFailed')))
    return () => { alive = false }
  }, [refreshKey, t])

  async function toggle(it: ArchivedReport) {
    if (open?.id === it.id) return setOpen(null)
    try {
      setOpen(await api.reportGet(it.id))
    } catch (e) {
      setErr((e as ApiError).message || t('loadFailed'))
    }
  }

  return (
    <Frame dense className="w-full min-w-0">
      <FrameHeader>
        <FrameTitle>{t('secHistory')}</FrameTitle>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-2">
        {err && <p className="text-13 text-destructive">{err}</p>}
        {items === null && !err && <p className="text-13 text-muted-foreground">{c('loading')}…</p>}
        {items?.length === 0 && <p className="text-13 text-muted-foreground">{t('historyEmpty')}</p>}
        {items?.map((it) => (
          <div key={it.id} className="rounded-lg [box-shadow:var(--shadow-ring-light)]">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <button type="button" onClick={() => void toggle(it)}
                className="flex flex-1 items-center gap-3 text-left" aria-expanded={open?.id === it.id}>
                <HugeiconsIcon icon={open?.id === it.id ? ChevronDownIcon : ChevronRightIcon} strokeWidth={2}
                  className="size-3.5 text-muted-foreground" />
                <Pill tone="gray">{t(PERIODS.find((p) => p.key === it.period)?.name ?? 'periodDaily')}</Pill>
                <Badge size="xs" variant={it.source === 'scheduled' ? 'info-light' : 'secondary'}>
                  {t(it.source === 'scheduled' ? 'sourceScheduled' : 'sourceManual')}
                </Badge>
                <span className="text-13 text-foreground">{it.boundary_key ?? it.label}</span>
                <span className="font-mono text-11 text-muted-foreground">{formatTs(it.generated_at)}</span>
                {it.health && it.health.prometheus === false && (
                  <Badge size="xs" variant="destructive-light">{t('healthPromDown')}</Badge>
                )}
              </button>
              <a className="text-12 text-primary underline-offset-2 hover:underline" href={api.reportExportUrl(it.id, 'md')} download>
                {t('downloadMd')}
              </a>
            </div>
            {open?.id === it.id && (
              <div className="px-3 pb-3">
                <ReportView report={open} archivedId={open.id} />
              </div>
            )}
          </div>
        ))}
      </FramePanel>
    </Frame>
  )
}
