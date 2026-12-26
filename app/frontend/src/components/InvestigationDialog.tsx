// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useState } from 'react'
import { useThinking } from '@/hooks/useThinking'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { toast } from 'sonner'
import { AlertCircleIcon, BellRingIcon, CheckIcon, ChevronDownIcon, ChevronRightIcon, Cancel01Icon, CopyIcon, Download01Icon, FileTextIcon, Loading03Icon, Share01Icon, ShieldAlertIcon, ShieldCheckIcon, SquareLock02Icon } from '@hugeicons/core-free-icons'
import { GatedButton } from '@/components/gated-button'
import { useGate } from '@/hooks/useGate'
import { useConfirm } from '@/hooks/useConfirm'
import { api, type ApiError, type InvestigateResponse } from '@/lib/api'
import { openUpgrade, useEntitlements } from '@/lib/entitlements'
import { Section } from '@/components/dialogs/shared'
import { confTone, confidenceLabel, sevTone } from '@/components/dialogs/tones'
import { streamInvestigate, type InvestigateStageEvent } from '@/lib/streamingClient'
import { Dialog, DialogContent, DialogHeader, DialogFooter, DialogTitle } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { NavDropdownAction, NavDropdownGeneric } from '@/components/NavDropdown'
import { LabelMono, Pill } from '@/components/ui/Pill'
import { Alert, AlertAction, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import {
  Timeline, TimelineContent, TimelineDate, TimelineHeader, TimelineIndicator, TimelineItem,
  TimelineSeparator, TimelineTitle,
} from '@/components/reui/timeline'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { feishuDelivered } from '@/lib/feishuReport'
import { setHandoff } from '@/lib/handoff'
import {
  getStatusLocal,
  loadStatuses,
  saveStatus,
  statusFor,
  statusLabel,
  STATUS_ORDER,
  type TriageStatus,
} from '@/lib/triageStatus'
import { useT, translate } from '@/lib/i18n'
import { cn, formatBytes } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { dialogsCopy } from '@/locales/dialogs'
import { upgradeCopy } from '@/locales/upgrade'
import { severityLabel } from '@/lib/severity'
import { alertTitle } from '@/lib/alertTitle'
import { BlockError } from '@/components/shared/block-states'

/*
 * InvestigationDialog — DEVELOP workflow color (blue), wider 840px frame.
 * Owns the investigate fetch and the optional incident-report export.
 */

type ReportPhase = 'idle' | 'pending' | 'done' | 'error'

export interface InvestigationDialogProps {
  open: boolean
  onOpenChange: (v: boolean) => void
  alert: Record<string, unknown> | null
  /** Ignored by the Prometheus backend; only namespaces the local disposition key. */
  index?: string
  windowMinutes?: number
  /* Disposition, delegated to the caller.
   *
   * Left alone, the dialog keyed the mark by `inv:<index>:<subject>` in the
   * triage namespace — a THIRD key space that neither 分诊 (keyed by cluster_id)
   * nor 实时告警 (keyed by alert_id, and a different server kind entirely) ever
   * reads. Marking 已处置 here therefore showed up nowhere, while the surface it
   * was opened from still listed the item as 未处置.
   *
   * A caller that owns a disposition for this subject passes both props; the
   * dialog then reads and writes THAT one. 查询页 (ChatPage) — an arbitrary ES doc with
   * no list behind it — passes neither and keeps the standalone `inv:` key. */
  dispo?: TriageStatus | null
  /** Resolves to false when the mark was refused and taken back. */
  onDispoChange?: (next: TriageStatus) => Promise<boolean>
}

export function InvestigationDialog({
  open,
  onOpenChange,
  alert: alertDoc,
  index = 'prometheus',
  windowMinutes,
  dispo: dispoProp,
  onDispoChange,
}: InvestigationDialogProps) {
  const t = useT(dialogsCopy)
  const c = useT(commonCopy)
  const u = useT(upgradeCopy)
  const { can } = useEntitlements()
  const thinking = useThinking()
  const feishuGate = useGate('write')
  const [confirm, confirmDialog] = useConfirm()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [data, setData] = useState<InvestigateResponse | null>(null)
  const [stages, setStages] = useState<InvestigateStageEvent[]>([])
  const [reqKey, setReqKey] = useState(0)
  // Callers build `alert` inline (alertToDoc / clusterToAlert), a new object on every
  // render, and the realtime page re-renders on each pushed alert. Keying the run on
  // the object restarted the investigation (and wiped a finished result) mid-read;
  // key it on the content instead.
  const alertKey = alertDoc ? JSON.stringify(alertDoc) : ''
  const doc = useMemo<typeof alertDoc>(() => (alertKey ? JSON.parse(alertKey) : null), [alertKey])
  const [reportPhase, setReportPhase] = useState<ReportPhase>('idle')
  const [reportSize, setReportSize] = useState<number>(0)
  const [reportError, setReportError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState<string | null>(null)
  const navigate = useNavigate()
  // 推送结论 (M2) — dispatch to Feishu targets.
  const [notifyState, setNotifyState] = useState<'idle' | 'sending' | 'sent' | 'none' | 'error'>('idle')
  const [notifyMsg, setNotifyMsg] = useState<string | null>(null)
  // Disposition (L2). Owned by the caller when it has a list to keep in sync
  // (see the props doc); otherwise local, keyed by the investigated subject.
  const delegated = !!onDispoChange
  const [localDispo, setLocalDispo] = useState<TriageStatus | null>(null)
  const dispo = delegated ? dispoProp ?? null : localDispo
  const dispoKey = data ? investigationKey(index, data) : null
  // The key names the subject, not one firing of it; see lib/triageStatus.
  const startsAt = typeof doc?.startsAt === 'string' ? doc.startsAt : null
  // 发送报告到飞书 (cloud doc + group).
  const [feishuState, setFeishuState] = useState<'idle' | 'sending' | 'done' | 'error'>('idle')
  const [feishuMsg, setFeishuMsg] = useState<string | null>(null)

  useEffect(() => {
    // Always reset to loading first so a re-open / target change never renders the
    // previous alert's result on the first frame. Done unconditionally (even when
    // closed) so the next open starts clean.
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reset when the dialog opens / target changes
    setLoading(true); setError(null); setData(null); setStages([])
    setReportPhase('idle'); setReportSize(0); setReportError(null)
    setNotifyState('idle'); setNotifyMsg(null); setLocalDispo(null)
    setFeishuState('idle'); setFeishuMsg(null)
    if (!open || !doc) { setLoading(false); return }
    let done = false
    // Consume the staged-progress SSE stream: each `stage` marker upserts the
    // live checklist (keyed so active→done replaces in place); the terminal
    // `result` frame lands the full investigation.
    const ctrl = streamInvestigate(
      { index, alert: doc, window_minutes: windowMinutes, reasoning: thinking },
      {
        onStage: (e) =>
          setStages((prev) => {
            const i = prev.findIndex((s) => s.key === e.key)
            if (i === -1) return [...prev, e]
            const next = prev.slice(); next[i] = e; return next
          }),
        onResult: (r) => { done = true; setData(r); setLoading(false) },
        onError: (msg) => { done = true; setError(msg || t('invErrInvestigate')); setLoading(false) },
      },
    )
    return () => { if (!done) ctrl.abort() }
  }, [open, doc, index, windowMinutes, reqKey, t])

  // Load any existing team disposition for the investigated subject. Skipped
  // when the caller owns it — its value is already the authoritative one.
  useEffect(() => {
    if (delegated || !dispoKey) return
    setLocalDispo(getStatusLocal(dispoKey, startsAt)) // instant paint from local cache
    void loadStatuses().then((all) => setLocalDispo(statusFor(all, dispoKey, startsAt)))
  }, [delegated, dispoKey, startsAt])

  function onToDetectionRule() {
    if (!data) return
    // Seed the alert-rule copilot with the confirmed fault so the operator
    // gets a Prometheus alert rule that catches it next time.
    const subject = data.affected_targets?.[0]
    const subjectHint = subject
      ? t('invSubjectHint', { type: subject.type, id: subject.id })
      : ''
    setHandoff('detection-rule', {
      question: t('invDetectionQuestion', {
        alertType: data.alert_type,
        subjectHint,
        summary: data.summary ?? '',
      }).trim(),
      index,
    })
    onOpenChange(false)
    navigate({ to: '/alert-rules' })
  }

  async function onNotify() {
    if (!data) return
    setNotifyState('sending'); setNotifyMsg(null)
    try {
      const r = await api.investigateNotify(data as unknown as Record<string, unknown>)
      if (r.dispatched > 0) {
        setNotifyState('sent'); setNotifyMsg(t('invNotifyPushed', { n: r.dispatched }))
      } else {
        setNotifyState('none')
        setNotifyMsg(t('invNotifyNoChannel'))
      }
    } catch (e) {
      setNotifyState('error')
      setNotifyMsg((e as ApiError).message || t('invNotifyFailed'))
    }
  }

  async function onChangeDispo(next: TriageStatus) {
    const prev = dispo
    if (delegated) {
      if (!(await onDispoChange!(next))) return
    } else {
      if (!dispoKey) return
      setLocalDispo(next)
      if ((await saveStatus(dispoKey, next, startsAt)) === 'denied') {
        setLocalDispo(prev)
        toast.error(translate(commonCopy, 'statusDenied'))
        return
      }
    }
    // 升级 → 询问是否推送值班；复用「推送结论」派发（同一批订阅目标）。
    if (next === 'escalated' && prev !== 'escalated' && notifyState !== 'sending' && notifyState !== 'sent') {
      void confirm(t('invConfirmEscalate'), { action: t('invNotify') }).then((ok) => { if (ok) void onNotify() })
    }
  }

  async function onSendReportToFeishu() {
    if (!data || !alertDoc) return
    setFeishuState('sending'); setFeishuMsg(null)
    try {
      const r = await api.reportIncident({
        index, alert: alertDoc,
        investigation: data as unknown as Record<string, unknown>,
        include_evidence: true,
      })
      // One composed action: create the shareable doc AND announce its link to
      // the group (the backend puts doc_url inside the group card), so the two
      // halves read as a single "publish the report" intent rather than two
      // separate noises. Re-click is guarded below (button locks after
      // success, or once the doc exists: sending again would create a second one).
      const res = await api.reportToFeishu({
        title: t('invReportTitle', { alertType: data.alert_type ?? '' }).trim(),
        markdown: r.markdown ?? '',
        severity: data.severity,
        to_doc: true,
        to_group: true,
      })
      const parts: string[] = []
      if (res.doc_url) parts.push(t('invFeishuDoc', { url: res.doc_url }))
      if (res.dispatched > 0) parts.push(t('invFeishuAnnounced', { n: res.dispatched }))
      if (res.errors?.length) parts.push(res.errors.join('；'))
      setFeishuMsg(parts.join(' · ') || t('invFeishuFailed'))
      setFeishuState(feishuDelivered(res) ? 'done' : 'error')
    } catch (e) {
      setFeishuMsg((e as ApiError).message || t('invFeishuFailed'))
      setFeishuState('error')
    }
  }

  async function onExportReport() {
    if (!data || !alertDoc) return
    setReportPhase('pending'); setReportError(null)
    try {
      const r = await api.reportIncident({
        index,
        alert: alertDoc,
        investigation: data as unknown as Record<string, unknown>,
        include_evidence: true,
      })
      const md = r.markdown ?? ''
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
      const safeType = (data.alert_type || 'incident').replace(/[^a-zA-Z0-9-_]+/g, '-')
      a.href = url
      a.download = `incident-report-${safeType}-${ts}.md`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      URL.revokeObjectURL(url)
      setReportSize(blob.size); setReportPhase('done')
    } catch (e) {
      const err = e as ApiError
      setReportError(err.message || t('invErrExport'))
      setReportPhase('error')
    }
  }

  async function onCopyReport() {
    if (!data || !alertDoc) return
    setCopyError(null)
    try {
      const r = await api.reportIncident({
        index,
        alert: alertDoc,
        investigation: data as unknown as Record<string, unknown>,
        include_evidence: true,
      })
      if (!navigator.clipboard?.writeText) throw new Error(t('clipboardUnsupported'))
      await navigator.clipboard.writeText(r.markdown ?? '')
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch (e) {
      const err = e as ApiError
      setCopyError(err.message || t('copyFailed'))
      setTimeout(() => setCopyError(null), 3000)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="investigation-dialog" className="flex flex-col gap-0 overflow-hidden p-0 sm:max-w-[840px] max-h-[86vh]">
        <DialogHeader className="flex-row items-start justify-between gap-4 border-b px-6 pt-5 pb-4">
          <div className="flex flex-col gap-1">
            {/* 标题上方原来还有一行小字「告警调查」：弹窗本身就是从「调查」按钮打开的，标题是告警名，够了。 */}
            {/* 模型没给 alert_type 时后端兜的是字符串 "unknown"，于是弹窗标题就是
                大写的 unknown —— 而这条告警叫什么我们本来就知道（规则名就在传进来
                的 alertDoc 里）。实测过一次：ES 里查不到对应原始事件时模型会略过
                alert_type，标题直接变成 unknown。 */}
            <DialogTitle className="text-base font-semibold">
              {alertTitle(data?.alert_type, alertDoc)}
            </DialogTitle>
          </div>
          <div className="flex shrink-0 items-center gap-2 pt-1 pr-8">{
            <>
              {data?.severity && <Pill tone={sevTone(data.severity)}>{data.severity === 'warning' ? t('sevWarning') : severityLabel(data.severity)}</Pill>}
              {data?.is_likely_false_positive && <Pill tone="sev-high">{t('invLikelyFp')}</Pill>}
              {data?.confidence && (
                <Pill tone={confTone(data.confidence)}>
                  <span className="label-mono mr-1 opacity-70">{t('confidence')}</span>
                  {confidenceLabel(data.confidence)}
                </Pill>
              )}
              {data?.agentic && (
                <Pill tone="sev-info">
                  <span className="label-mono mr-1 opacity-70">{t('invAgenticRounds')}</span>
                  {t('invRounds', { n: data.agentic_steps ?? 0 })}
                </Pill>
              )}
            </>
          }</div>
        </DialogHeader>
        <div className="flex-1 min-h-0 space-y-4 overflow-auto px-6 py-5">
          {loading && <LoadingBlock stages={stages} />}
          {error && (
            <BlockError
              message={error}
              onRetry={() => { setError(null); setReqKey((n) => n + 1) }}
            />
          )}
          {!loading && !error && data && (
            <>
              <InvestigationContent data={data} />
              {!data.agentic && !can('agentic_investigation') && (
                <Alert variant="info" role="note">
                  <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} aria-hidden="true" />
                  <AlertDescription>{t('invBasicOnly')}</AlertDescription>
                  <AlertAction>
                    <Button variant="outline" size="sm" onClick={() => openUpgrade('agentic_investigation')}>
                      {u('aboutEnterprise')}
                    </Button>
                  </AlertAction>
                </Alert>
              )}
              <InvestigationNextSteps
                dispo={dispo}
                onChangeDispo={(s) => void onChangeDispo(s)}
                onToDetectionRule={onToDetectionRule}
                onNotify={onNotify}
                notifyState={notifyState}
                notifyMsg={notifyMsg}
              />
            </>
          )}
        </div>
        <DialogFooter className="mx-0 mb-0 px-6 py-4">
          {reportPhase === 'pending' && (
            <span className="mr-auto text-12 text-fg-muted">{t('invGeneratingReport')}</span>
          )}
          {reportPhase === 'done' && (
            <span className="mr-auto text-12 text-success-foreground">
              {t('invDownloaded', { size: formatBytes(reportSize) })}
            </span>
          )}
          {reportPhase === 'error' && reportError && (
            <span className="mr-auto truncate text-12 text-destructive">{reportError}</span>
          )}
          {copyError && (
            <span className="mr-auto truncate text-12 text-destructive">{copyError}</span>
          )}
          {feishuMsg && !copyError && (
            <span className={cn('mr-auto truncate text-12', feishuState === 'error' ? 'text-destructive' : 'text-fg-muted')} title={feishuMsg}>{feishuMsg}</span>
          )}
          <Button variant="outline" onClick={() => onOpenChange(false)}>{c('close')}</Button>
          {/* 菜单里三项都要先生成事件报告：许可不含时整个换成一个带锁的入口。 */}
          {can('incident_report') ? (
            <NavDropdownGeneric
              align="end"
              trigger={
                <Button variant="outline" className="rounded-full" disabled={!data || reportPhase === 'pending'}>
                  {reportPhase === 'pending' || feishuState === 'sending' ? (
                    <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />
                  ) : (
                    <HugeiconsIcon icon={Share01Icon} strokeWidth={2} className="size-3.5" />
                  )}
                  {t('exportShare')}
                  <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} className="size-3.5 opacity-70" />
                </Button>
              }
            >
              <NavDropdownAction
                onSelect={onCopyReport}
                disabled={!data || reportPhase === 'pending'}
                icon={copied ? <HugeiconsIcon icon={CheckIcon} strokeWidth={2} className="size-4" /> : <HugeiconsIcon icon={CopyIcon} strokeWidth={2} className="size-4" />}
                label={copied ? t('copied') : t('copyMarkdown')}
              />
              <NavDropdownAction
                onSelect={onExportReport}
                disabled={!data || reportPhase === 'pending'}
                icon={reportPhase === 'pending' ? <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" /> : <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-4" />}
                label={t('invExportReport')}
              />
              <NavDropdownAction
                onSelect={onSendReportToFeishu}
                disabled={!data || !feishuGate.allowed || feishuState === 'sending' || feishuState === 'done'}
                icon={
                  feishuState === 'sending' ? <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" />
                    : feishuState === 'done' ? <HugeiconsIcon icon={CheckIcon} strokeWidth={2} className="size-4" />
                    : <HugeiconsIcon icon={FileTextIcon} strokeWidth={2} className="size-4" />
                }
                label={feishuState === 'done' ? t('sentToFeishu') : t('sendToFeishu')}
                hint={feishuGate.allowed ? t('feishuHint') : feishuGate.reason}
              />
            </NavDropdownGeneric>
          ) : (
            <Button variant="outline" className="rounded-full" onClick={() => openUpgrade('incident_report')}>
              <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {t('exportShare')}
            </Button>
          )}
        </DialogFooter>
        {confirmDialog}
      </DialogContent>
    </Dialog>
  )
}

/** Stable disposition/handoff key for an investigated subject: the primary
 * affected asset if the model named one, else the alert type. Same entity →
 * same key, so a mark here reconciles with the triage board. */
function investigationKey(index: string, data: InvestigateResponse): string {
  const a = data.affected_targets?.[0]
  const subject = a ? `${a.type}:${a.id}` : data.alert_type || 'unknown'
  return `inv:${index}:${subject}`
}

/* The exits the investigation dialog was missing (audit M2/L2): mark a
 * disposition (team-shared), turn the confirmed fault into an alert rule,
 * or push the conclusion to the team — so 调查 → 报告 is no longer a dead-end. */
function InvestigationNextSteps({
  dispo,
  onChangeDispo,
  onToDetectionRule,
  onNotify,
  notifyState,
  notifyMsg,
}: {
  dispo: TriageStatus | null
  onChangeDispo: (s: TriageStatus) => void
  onToDetectionRule: () => void
  onNotify: () => void
  notifyState: 'idle' | 'sending' | 'sent' | 'none' | 'error'
  notifyMsg: string | null
}) {
  const t = useT(dialogsCopy)
  const gate = useGate('write')

  return (
    <section className="mt-6 space-y-3 rounded-xl bg-accent px-4 py-3.5 [box-shadow:var(--shadow-ring-light)]">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
        <LabelMono>{t('invDisposition')}</LabelMono>
        {STATUS_ORDER.map((s) => {
          const on = dispo === s
          return (
            <button
              key={s}
              type="button"
              onClick={() => { if (gate.allowed) onChangeDispo(s) }}
              aria-pressed={on}
              aria-disabled={!gate.allowed || undefined}
              title={gate.allowed ? undefined : gate.reason}
              className={cn(
                'rounded-full px-2.5 py-1 text-12 transition-colors aria-disabled:cursor-not-allowed aria-disabled:opacity-50',
                on
                  ? 'bg-foreground font-semibold text-primary-foreground'
                  : 'font-medium text-muted-foreground [box-shadow:var(--shadow-ring-light)] hover:text-foreground',
              )}
            >
              {statusLabel(s)}
            </button>
          )
        })}
      </div>
      <div className="flex flex-wrap items-center gap-2 [box-shadow:0_1px_0_var(--color-line)_inset] pt-3">
        <Button variant="outline" className="rounded-full" size="sm" onClick={onToDetectionRule} title={t('invToDetectionRuleTitle')}>
          <HugeiconsIcon icon={ShieldCheckIcon} strokeWidth={2} className="size-3.5 text-preview" />
          {t('invToDetectionRule')}
        </Button>
        <GatedButton
          gate="write"
          variant="outline" className="rounded-full"
          size="sm"
          onClick={onNotify}
          disabled={notifyState === 'sending' || notifyState === 'sent'}
          title={t('invNotifyTitle')}
        >
          {notifyState === 'sending' ? <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" /> : <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} className="size-3.5" />}
          {notifyState === 'sent' ? t('invNotified') : t('invNotify')}
        </GatedButton>
        {notifyMsg && (
          <span
            className={cn(
              'text-12',
              notifyState === 'sent' ? 'text-success-foreground'
                : notifyState === 'error' ? 'text-destructive'
                : 'text-fg-muted',
            )}
          >
            {notifyMsg}
          </span>
        )}
      </div>
    </section>
  )
}

export function InvestigationContent({ data }: { data: InvestigateResponse }) {
  const t = useT(dialogsCopy)
  return (
    <div className="space-y-6">
      {data.degraded && <DegradedBanner reason={data.degraded_reason} />}

      {data.summary && (
        <p className="text-16 text-foreground" style={{ lineHeight: 1.6 }}>{data.summary}</p>
      )}

      {data.is_likely_false_positive && data.false_positive_reason && (
        <Section title={t('invSecFp')}>
          {/* 卡里原来又印了一遍区块标题「误报判断」。 */}
          <div className={cn('flex items-start gap-2 rounded-lg bg-accent px-4 py-3', '[box-shadow:var(--shadow-ring-light)]')}>
            <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} aria-hidden="true" className="mt-1 size-3.5 shrink-0 text-muted-foreground" />
            <p className="text-14 leading-[1.55] text-fg-strong">{data.false_positive_reason}</p>
          </div>
        </Section>
      )}

      {data.timeline?.length > 0 && (
        <Section title={t('invSecTimeline')}>
          {/* 时间线留在折叠区外：调查会把故障前的劣化过程（收光先降、错包先涨）写进这里，
              它是结论的一部分，不是复核材料。
              事件时间线：竖线 + 圆点 + 等宽时间 + 事件。 */}
          <Timeline defaultValue={data.timeline.length}>
            {data.timeline.map((ev, i) => (
              <TimelineItem key={i} step={i + 1} className="group-data-[orientation=vertical]/timeline:not-last:pb-4">
                <TimelineHeader>
                  <TimelineSeparator className="bg-border group-data-[orientation=vertical]/timeline:h-[calc(100%-1rem-0.5rem)] group-data-[orientation=vertical]/timeline:translate-y-5" />
                  <TimelineDate className="font-mono text-12 text-muted-foreground">{ev.time}</TimelineDate>
                  <TimelineIndicator className="size-2.5 border-none bg-primary group-data-[orientation=vertical]/timeline:-left-6 group-data-[orientation=vertical]/timeline:top-1.5" />
                </TimelineHeader>
                <TimelineContent className="text-14 leading-[1.55] text-foreground">{ev.event}</TimelineContent>
              </TimelineItem>
            ))}
          </Timeline>
        </Section>
      )}

      {data.probable_causes?.length > 0 && (
        <Section title={t('invSecCauses')}>
          <div className={cn('overflow-hidden rounded-lg bg-card', '[box-shadow:var(--shadow-ring-light)]')}>
            <table className="w-full text-left">
              <thead>
                <tr className="[box-shadow:0_1px_0_var(--color-line)_inset]">
                  <th scope="col" className="px-3 py-2 align-middle"><LabelMono>ID</LabelMono></th>
                  <th scope="col" className="px-3 py-2 align-middle"><LabelMono>{t('invColCause')}</LabelMono></th>
                  <th scope="col" className="px-3 py-2 align-middle"><LabelMono>{t('invColEvidence')}</LabelMono></th>
                </tr>
              </thead>
              <tbody>
                {data.probable_causes.map((m, i) => (
                  <tr key={`${m.id}-${i}`} className={cn('align-top', i > 0 && '[box-shadow:0_1px_0_var(--color-line)_inset]')}>
                    <td className="px-3 py-2"><Pill tone="gray"><code className="font-mono text-11">{m.id}</code></Pill></td>
                    <td className="px-3 py-2 text-13 text-foreground">{m.name}</td>
                    <td className="px-3 py-2 text-13 leading-[1.5] text-fg-muted">{m.evidence}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {data.recommended_actions?.length > 0 && (
        <Section title={t('invSecRecommendation')}>
          <ol className="space-y-1.5">
            {data.recommended_actions.map((s, i) => (
              <li key={i} className="flex items-start gap-3 text-14 leading-[1.55] text-foreground">
                <span className="mt-[1px] inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary font-mono text-11 text-fg-muted">{i + 1}</span>
                <span>{s}</span>
              </li>
            ))}
          </ol>
        </Section>
      )}

      {/* 结论（摘要 / 误报 / 时间线 / 原因 / 建议）默认展开；关联信号、证据查询、
          知识库、资产、调用轨迹是「为什么这么判」，复核时才看，收进一个折叠区。 */}
      <Collapsible className="space-y-6">
        <CollapsibleTrigger className="group/details inline-flex items-center gap-1 rounded-sm text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
          <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} aria-hidden="true"
            className="size-3.5 transition-transform group-data-[panel-open]/details:rotate-90" />
          {t('invSecDetails')}
        </CollapsibleTrigger>
        <CollapsibleContent className="space-y-6">
      {data.correlated_signals?.length > 0 && (
        <Section title={t('invSecSignals')}>
          <ul className="space-y-2">
            {data.correlated_signals.map((s, i) => (
              <li key={i} className="flex items-start gap-2 text-14 leading-[1.55]">
                <span className="mt-[7px] block size-1.5 shrink-0 rounded-full bg-info" aria-hidden="true" />
                <span>
                  <code className="font-mono text-12 text-develop">{s.signal}</code>
                  {s.evidence && <><span className="text-fg-faint"> · </span><span className="text-fg-strong">{s.evidence}</span></>}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {(data.evidence?.length ?? 0) > 0 && (
        <Section title={t('invSecEvidence')}>
          <ul className="space-y-1">
            {data.evidence!.map((e, i) => (
              <li key={i} className="flex items-start justify-between gap-3 text-12">
                <code className="min-w-0 break-all font-mono text-fg-muted">{e.query}</code>
                <span className="shrink-0 tabular-nums text-muted-foreground">{t('invEvidenceSeries', { n: e.series_count })}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {(data.kb_sources?.length ?? 0) > 0 && (
        <Section title={t('invSecKb')}>
          <div className="flex flex-wrap gap-1.5">
            {data.kb_sources!.map((k) => (
              <Pill key={k.doc_id} tone="gray">{k.title}</Pill>
            ))}
          </div>
        </Section>
      )}

      {data.affected_targets?.length > 0 && (
        <Section title={t('invSecAssets')}>
          <div className="flex flex-wrap gap-1.5">
            {data.affected_targets.map((a, i) => (
              <Pill key={`${a.type}-${a.id}-${i}`} tone="gray">
                <code className="font-mono text-11">{a.type}:{a.id}</code>
              </Pill>
            ))}
          </div>
        </Section>
      )}

      {data.agentic && data.tool_trace && data.tool_trace.length > 0 && (
        <TraceSection trace={data.tool_trace} />
      )}

      {/* 用了多少上下文 / 知识库段落是「这份结论从哪来」，原来散在标题栏的状态胶囊
          旁边，跟严重度、置信度抢位置。挪到末尾和调用轨迹一起。 */}
      {(typeof data.context_count === 'number' || (data.rag_chunks_used ?? 0) > 0) && (
        <p className="font-mono text-11 text-muted-foreground">
          {[
            typeof data.context_count === 'number' ? t('invContextCount', { n: data.context_count }) : null,
            (data.rag_chunks_used ?? 0) > 0 ? t('invRagCount', { n: data.rag_chunks_used ?? 0 }) : null,
          ].filter(Boolean).join(' · ')}
        </p>
      )}
        </CollapsibleContent>
      </Collapsible>
    </div>
  )
}

function TraceSection({
  trace,
}: {
  trace: NonNullable<InvestigateResponse['tool_trace']>
}) {
  const t = useT(dialogsCopy)
  const failed = trace.filter((s) => s.error).length
  /* agentic 的工具调用轨迹：Frame 卡头写「N 步，M 步失败」，
     面板里一条 Timeline，每步一个节点（成功 = 主色勾，失败 = 红叉），节点下面一个可折叠的
     小 Frame 装工具名 / 索引 / 命中数或错误；失败的默认展开。 */
  return (
    <Frame stacked spacing="sm" className="w-full">
      <FrameHeader>
        <div className="flex min-w-0 flex-col gap-0.5">
          <FrameTitle>{t('invSecAgentic')}</FrameTitle>
          <FrameDescription className="text-xs">
            {failed > 0 ? t('invTraceFailed', { n: trace.length, f: failed }) : t('invTraceOk', { n: trace.length })}
          </FrameDescription>
        </div>
      </FrameHeader>
      <FramePanel>
        <Timeline defaultValue={trace.length}>
          {trace.map((step, i) => {
            const idx = parseTraceIndex(step.args)
            return (
              <TimelineItem key={i} step={i + 1}>
                <TimelineHeader>
                  <TimelineSeparator className="bg-border group-data-[orientation=vertical]/timeline:h-[calc(100%-1.25rem-0.5rem)] group-data-[orientation=vertical]/timeline:translate-y-6" />
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <TimelineTitle className="font-mono text-sm font-semibold">{step.tool}</TimelineTitle>
                    {idx && <span className="font-mono text-11 text-muted-foreground">{idx}</span>}
                    {step.error
                      ? <Badge size="sm" variant="destructive-light">{t('invStepFailed')}</Badge>
                      : <span className="text-xs tabular-nums text-muted-foreground">{t('invStepHits', { n: step.hit_count })}</span>}
                  </div>
                  <TimelineIndicator
                    className={cn(
                      'flex size-5 items-center justify-center border-none bg-primary text-primary-foreground',
                      step.error && 'bg-destructive/10 text-destructive dark:bg-destructive/20',
                    )}
                  >
                    <HugeiconsIcon icon={step.error ? Cancel01Icon : CheckIcon} strokeWidth={2} className="size-3" aria-hidden="true" />
                  </TimelineIndicator>
                </TimelineHeader>
                <TimelineContent className="mt-2">
                  <Frame stacked dense spacing="sm">
                    <Collapsible defaultOpen={!!step.error} className="group/collapsible">
                      <CollapsibleTrigger type="button" className="flex w-full" aria-label={step.tool}>
                        <FrameHeader className="flex grow flex-row items-center justify-between gap-2">
                          <span className="min-w-0 truncate text-sm font-medium text-muted-foreground">{t('invStepArgs')}</span>
                          <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} className="size-4 shrink-0 text-muted-foreground transition-transform duration-200 group-data-open/collapsible:rotate-90" aria-hidden="true" />
                        </FrameHeader>
                      </CollapsibleTrigger>
                      <CollapsibleContent>
                        <FramePanel className="space-y-2">
                          <pre className="overflow-x-auto whitespace-pre-wrap break-all font-mono text-11 leading-[1.5] text-fg-muted">{step.args}</pre>
                          {step.error && (
                            <div className="font-mono text-11 leading-[1.5] text-destructive">{step.error}</div>
                          )}
                        </FramePanel>
                      </CollapsibleContent>
                    </Collapsible>
                  </Frame>
                </TimelineContent>
              </TimelineItem>
            )
          })}
        </Timeline>
      </FramePanel>
    </Frame>
  )
}

/** Best-effort pull of the `index` out of the tool-call args JSON for display. */
function parseTraceIndex(args: string): string | null {
  try {
    const o = JSON.parse(args) as { query?: unknown }
    return typeof o.query === 'string' ? o.query : null
  } catch {
    return null
  }
}

function DegradedBanner({ reason }: { reason?: InvestigateResponse['degraded_reason'] }) {
  const t = useT(dialogsCopy)
  return (
    <div
      role="status"
      className={cn(
        'flex items-start gap-3 rounded-xl bg-accent px-4 py-3',
        '[box-shadow:var(--shadow-ring-light)]',
      )}
    >
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="flex-1 text-13 leading-[1.5] text-fg-muted">
        <div className="mb-0.5 font-medium text-foreground">{t('degradedTitle')}</div>
        {t(reason === 'no_llm' ? 'invDegradedNoLlm' : 'invDegradedBody')}
      </div>
    </div>
  )
}

function LoadingBlock({ stages }: { stages: InvestigateStageEvent[] }) {
  const t = useT(dialogsCopy)
  // Before the first SSE stage lands, keep the original single-line spinner so an
  // empty box never flashes.
  if (stages.length === 0) {
    return (
      <div role="status" className="flex items-center gap-3 px-1 py-8 text-14 text-fg-muted">
        <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} aria-hidden="true" className="size-4 animate-spin text-info" />
        <span>{t('invAnalysing')}</span>
      </div>
    )
  }
  const done = stages.filter((s) => s.status === 'done').length
  /* 进度阶段：完成的是主色勾，进行中的是带光环的转圈。 */
  return (
    <div className="px-1 py-6" role="status" aria-live="polite">
      <Timeline value={done}>
        {stages.map((s, i) => (
          <TimelineItem key={s.key} step={i + 1} className="group-data-[orientation=vertical]/timeline:not-last:pb-4">
            <TimelineHeader>
              <TimelineSeparator className="bg-border group-data-[orientation=vertical]/timeline:h-[calc(100%-1.25rem-0.5rem)] group-data-[orientation=vertical]/timeline:translate-y-6" />
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <TimelineTitle className={cn('text-sm', s.status === 'done' ? 'text-foreground' : 'font-semibold text-fg-strong')}>
                  {s.label}{s.status === 'active' && '…'}
                </TimelineTitle>
                {s.detail && <span className="font-mono text-12 text-muted-foreground">{s.detail}</span>}
              </div>
              <TimelineIndicator
                className={cn(
                  'flex size-5 items-center justify-center border-none',
                  s.status === 'done' ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground ring-2 ring-primary/20',
                )}
              >
                {s.status === 'done'
                  ? <HugeiconsIcon icon={CheckIcon} strokeWidth={2} className="size-3" aria-hidden="true" />
                  : <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3 animate-spin text-info" aria-hidden="true" />}
              </TimelineIndicator>
            </TimelineHeader>
          </TimelineItem>
        ))}
      </Timeline>
    </div>
  )
}


