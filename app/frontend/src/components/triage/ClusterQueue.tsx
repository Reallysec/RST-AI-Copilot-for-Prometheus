// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMemo, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Cancel01Icon, Clock01Icon, CopyIcon, LayoutThreeColumnIcon, NotificationOff01Icon, SparklesIcon, Tick02Icon,
} from '@hugeicons/core-free-icons'
import { useTable, type ColumnDef, type RowSelectionState } from '@tanstack/react-table'

import { cn, httpUrl } from '@/lib/utils'
import { NoisePanel } from '@/components/network/NoisePanel'
import { toast } from 'sonner'
import { translate, useT, uiLocale } from '@/lib/i18n'
import { dialogsCopy } from '@/locales/dialogs'
import { SeverityBadge } from '@/components/severity-badge'
import type { TriageCluster } from '@/lib/api'
import { STATUS_ORDER, statusLabel, type TriageStatus } from '@/lib/triageStatus'
import { triageCopy } from '@/locales/triage'
import { commonCopy } from '@/locales/common'
import { copyText } from '@/lib/clipboard'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import { DataGrid, dataGridFeatures, type DataGridFeatures } from '@/components/reui/data-grid/data-grid'
import { DataGridColumnHeader } from '@/components/reui/data-grid/data-grid-column-header'
import { DataGridScrollArea } from '@/components/reui/data-grid/data-grid-scroll-area'
import {
  DataGridTable, DataGridTableRowSelect, DataGridTableRowSelectAll,
} from '@/components/reui/data-grid/data-grid-table'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { GatedButton } from '@/components/gated-button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import {
  Sheet, SheetClose, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle,
} from '@/components/ui/sheet'

/*
 * 分诊结果队列：
 * 风险分档的队列表 + 勾选后出现的批量处置条 + 点行打开的详情 Sheet。
 * 原来是一摞卡片（每个聚类一张，处置按钮、对比、调查、告警 ID 都摊在卡上），
 * 30 个聚类要滚三屏才看全；现在一屏一张表，细节收进右侧抽屉。
 *
 * 容器用 Frame（全站只用一种面），处置分「已处置 / 误报 / 升级 / 打开」四档。
 */

export type QueueCluster = TriageCluster

const STATUS_VARIANT: Record<TriageStatus, BadgeProps['variant']> = {
  open: 'outline',
  handled: 'success-light',
  fp: 'secondary',
  escalated: 'destructive-light',
}

function normalizeSev(s: string): 'critical' | 'warning' {
  return s === 'critical' ? 'critical' : 'warning' // D4: two levels
}

/** 「sw-01、sw-02 等 5 台」 */
function devicesText(c: QueueCluster, more: (n: number) => string): string {
  const names = c.subjects.slice(0, 2).map((s) => s.instance).join(', ')
  return c.subject_count > 2 ? `${names} ${more(c.subject_count - 2)}` : names
}

function fmtTime(s: string | null): string {
  if (!s) return '—'
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString(uiLocale(), { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}

export function ClusterQueue({
  clusters, statuses, compareIds, onChangeStatus, onToggleCompare, onInvestigate, onSilence, emptyText,
  count, toolbar,
}: {
  /** 卡头标题旁的条数（筛选时写成 shown / total）。 */
  count?: ReactNode
  /** 卡头右侧：筛选控件。筛的就是这张表，所以挂在表自己的头上。 */
  toolbar?: ReactNode
  clusters: QueueCluster[]
  statuses: Record<string, TriageStatus>
  compareIds: string[]
  onChangeStatus: (c: QueueCluster, next: TriageStatus) => void
  onToggleCompare: (id: string) => void
  onInvestigate: (c: QueueCluster) => void
  onSilence: (c: QueueCluster) => void
  emptyText: string
}) {
  const t = useT(triageCopy)
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({})
  const [active, setActive] = useState<QueueCluster | null>(null)

  const columns = useMemo<ColumnDef<DataGridFeatures, QueueCluster>[]>(() => [
    {
      id: 'select',
      header: () => <DataGridTableRowSelectAll />,
      cell: ({ row }) => <DataGridTableRowSelect row={row} />,
      enableSorting: false,
      enableResizing: false,
      size: 40,
      meta: { cellClassName: '', headerClassName: '' },
    },
    {
      accessorKey: 'priority_rank',
      id: 'rank',
      header: ({ column }) => <DataGridColumnHeader title="#" column={column} />,
      cell: ({ row }) => <span className="font-semibold tabular-nums">#{row.original.priority_rank}</span>,
      size: 56,
      enableSorting: true,
      meta: { headerTitle: '#' },
    },
    {
      accessorKey: 'severity',
      id: 'severity',
      header: ({ column }) => <DataGridColumnHeader title={t('colSeverity')} column={column} />,
      cell: ({ row }) => {
        const sev = normalizeSev(row.original.severity)
        return <SeverityBadge severity={sev} />
      },
      size: 96,
      enableSorting: true,
      meta: { headerTitle: t('colSeverity') },
    },
    {
      accessorKey: 'alertname',
      id: 'intent',
      header: ({ column }) => <DataGridColumnHeader title={t('colIntent')} column={column} />,
      cell: ({ row }) => (
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="truncate font-medium">{row.original.alertname}</span>
            {row.original.fault_type && <Badge size="sm" variant="secondary">{row.original.fault_type}</Badge>}
            {row.original.should_escalate && <Badge size="sm" variant="destructive-light">{t('suggestEscalate')}</Badge>}
          </span>
          <code className="truncate font-mono text-11 text-muted-foreground">
            {devicesText(row.original, (n) => t('moreDevices', { n }))}
          </code>
        </div>
      ),
      minSize: 220,
      enableSorting: false,
      meta: { headerTitle: t('colIntent'), autoSize: true },
    },
    {
      accessorKey: 'count',
      id: 'count',
      header: ({ column }) => <DataGridColumnHeader title={t('colCount')} column={column} />,
      cell: ({ row }) => <span className="tabular-nums">{row.original.count}</span>,
      size: 72,
      enableSorting: true,
      meta: { headerTitle: t('colCount') },
    },
    {
      accessorKey: 'last_seen',
      id: 'span',
      header: ({ column }) => <DataGridColumnHeader title={t('colSpan')} column={column} />,
      cell: ({ row }) => (
        <span className="inline-flex items-center gap-1 whitespace-nowrap font-mono text-11 text-muted-foreground">
          <HugeiconsIcon icon={Clock01Icon} strokeWidth={2} className="size-3" />
          {fmtTime(row.original.first_seen)} → {fmtTime(row.original.last_seen)}
        </span>
      ),
      size: 200,
      enableSorting: true,
      meta: { headerTitle: t('colSpan') },
    },
    {
      id: 'status',
      header: ({ column }) => <DataGridColumnHeader title={t('dispositionLabel')} column={column} />,
      cell: ({ row }) => {
        const c = row.original
        const st = statuses[c.cluster_id] ?? 'open'
        return (
          <div onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
            <Select value={st} onValueChange={(v) => onChangeStatus(c, (v ?? st) as TriageStatus)}>
              <SelectTrigger size="sm" className="h-7! w-28" aria-label={t('dispositionLabel')}>
                <SelectValue>{(v) => <Badge size="sm" variant={STATUS_VARIANT[String(v) as TriageStatus]}>{statusLabel(String(v) as TriageStatus)}</Badge>}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {STATUS_ORDER.map((s) => <SelectItem key={s} value={s}>{statusLabel(s)}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
        )
      },
      size: 130,
      enableSorting: false,
      meta: { headerTitle: t('dispositionLabel') },
    },
    {
      id: 'actions',
      header: () => <span className="sr-only">{t('colActions')}</span>,
      cell: ({ row }) => {
        const c = row.original
        const inCompare = compareIds.includes(c.cluster_id)
        return (
          <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
            <GatedButton variant="ghost" size="icon-sm" aria-label={t('silence')} title={t('silenceTitle')} onClick={() => onSilence(c)}>
              <HugeiconsIcon icon={NotificationOff01Icon} strokeWidth={2} className="size-3.5" />
            </GatedButton>
            <Button
              variant={inCompare ? 'secondary' : 'ghost'}
              size="icon-sm"
              aria-pressed={inCompare}
              aria-label={t('compare')}
              title={t('addToCompareTitle')}
              onClick={() => onToggleCompare(c.cluster_id)}
            >
              <HugeiconsIcon icon={LayoutThreeColumnIcon} strokeWidth={2} className="size-3.5" />
            </Button>
            <Button variant="ghost" size="sm" onClick={() => onInvestigate(c)} title={t('investigateTitle')}>
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
              {t('investigate')}
            </Button>
          </div>
        )
      },
      size: 160,
      enableSorting: false,
      enableResizing: false,
    },
  ], [t, statuses, compareIds, onChangeStatus, onToggleCompare, onInvestigate, onSilence])

  const table = useTable({
    features: dataGridFeatures,
    columns,
    data: clusters,
    getRowId: (r) => r.cluster_id,
    state: { rowSelection },
    enableRowSelection: true,
    onRowSelectionChange: setRowSelection,
  })
  const selected = table.getSelectedRowModel().rows.map((r) => r.original)

  const bulk = (next: TriageStatus) => {
    for (const c of selected) onChangeStatus(c, next)
    setRowSelection({})
  }

  return (
    <>
      <DataGrid
        table={table}
        recordCount={clusters.length}
        emptyMessage={emptyText}
        onRowClick={(c) => setActive(c)}
        tableLayout={{ dense: true, rowBorder: true, headerSticky: true, columnsResizable: false, columnsMovable: false }}
        tableClassNames={{
          bodyRow: '[&>td]:h-14',
          edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
        }}
      >
        <Frame dense spacing="sm" className="w-full min-w-0">
          <FrameHeader className="flex-row flex-wrap items-center justify-between gap-3">
            {/* 「点行看详情」靠悬停时的手型和高亮就够了。 */}
            <div className="flex min-w-0 items-baseline gap-2">
              <FrameTitle className="text-balance">{t('queueTitle')}</FrameTitle>
              {count != null && <span className="text-xs text-muted-foreground tabular-nums">{count}</span>}
            </div>
            {toolbar && <div className="flex flex-wrap items-center gap-2">{toolbar}</div>}
          </FrameHeader>
          <FramePanel className="p-0! shadow-none!">
            {selected.length > 0 && (
              <>
                {/* 批量处置条：四档处置。 */}
                <div className="flex flex-col gap-3 bg-muted/25 px-(--frame-panel-header-px) py-3 lg:flex-row lg:items-center lg:justify-between">
                  <span className="min-w-0 text-sm font-medium">{t('bulkSelected', { n: selected.length })}</span>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" onClick={() => bulk('handled')}>
                      <HugeiconsIcon icon={Tick02Icon} strokeWidth={2} className="size-3.5" />
                      {statusLabel('handled')}
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => bulk('fp')}>{statusLabel('fp')}</Button>
                    <Button size="sm" variant="outline" onClick={() => bulk('escalated')}>{statusLabel('escalated')}</Button>
                    <Button size="sm" variant="outline" onClick={() => bulk('open')}>{statusLabel('open')}</Button>
                    <Button size="sm" variant="ghost" onClick={() => setRowSelection({})}>
                      <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" />
                      {t('clearSelection')}
                    </Button>
                  </div>
                </div>
                <Separator />
              </>
            )}
            <DataGridScrollArea>
              <DataGridTable />
            </DataGridScrollArea>
          </FramePanel>
        </Frame>
      </DataGrid>

      <ClusterDetailSheet
        cluster={active}
        status={active ? statuses[active.cluster_id] ?? 'open' : 'open'}
        onOpenChange={(v) => !v && setActive(null)}
        onChangeStatus={onChangeStatus}
        onInvestigate={onInvestigate}
        onSilence={onSilence}
      />
    </>
  )
}

/* ---------------- 详情抽屉 ---------------- */

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-11 font-medium uppercase tracking-wide text-muted-foreground">{label}</span>
      <div className="text-sm leading-relaxed">{children}</div>
    </div>
  )
}

function ClusterDetailSheet({
  cluster, status, onOpenChange, onChangeStatus, onInvestigate, onSilence,
}: {
  cluster: QueueCluster | null
  status: TriageStatus
  onOpenChange: (v: boolean) => void
  onChangeStatus: (c: QueueCluster, next: TriageStatus) => void
  onInvestigate: (c: QueueCluster) => void
  onSilence: (c: QueueCluster) => void
}) {
  const t = useT(triageCopy)
  const c = useT(commonCopy)
  /* 记的是哪一台被复制了：原来是一个布尔，点一行的复制，所有行都打勾。 */
  const [copied, setCopied] = useState<string | null>(null)
  const sev = cluster ? normalizeSev(cluster.severity) : 'warning'

  return (
    <Sheet open={cluster !== null} onOpenChange={onOpenChange}>
      <SheetContent side="right" variant="inset" showCloseButton={false} className="flex flex-col gap-0 p-0">
        {cluster && (
          <>
            <SheetHeader className="shrink-0 gap-2 border-b px-5 pt-5 pb-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col gap-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-lg font-semibold tabular-nums">#{cluster.priority_rank}</span>
                    <SeverityBadge severity={sev} />
                    <Badge size="sm" variant={STATUS_VARIANT[status]}>{statusLabel(status)}</Badge>
                    {cluster.is_likely_fp && <Badge size="sm" variant="secondary">{t('likelyFp')}</Badge>}
                  </div>
                  <SheetTitle className="text-base">{cluster.alertname}{cluster.fault_type ? ` · ${cluster.fault_type}` : ''}</SheetTitle>
                  <SheetDescription className="font-mono text-xs">
                    {t('alertsN', { n: cluster.count })} · {fmtTime(cluster.first_seen)} → {fmtTime(cluster.last_seen)}
                  </SheetDescription>
                </div>
                <SheetClose render={<Button variant="ghost" size="icon-sm" aria-label={c('close')} className="-me-1.5 -mt-1.5" />}>
                  <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
                </SheetClose>
              </div>
            </SheetHeader>

            <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-4">
              <Row label={t('devicesLabel', { n: cluster.subject_count })}>
                <div className="flex flex-col gap-1.5">
                  {cluster.subjects.map((d) => (
                    <div key={d.instance} className="flex flex-wrap items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 [box-shadow:var(--shadow-ring-light)]">
                      <code className="font-mono text-12">{d.instance}</code>
                      {(['vendor', 'model', 'role', 'site', 'owner'] as const).map((k) => typeof d[k] === 'string' && d[k] ? (
                        <Badge key={k} size="sm" variant="outline">{String(d[k])}</Badge>
                      ) : null)}
                      <Button variant="ghost" size="icon-xs" className="ms-auto"
                        aria-label={copied === d.instance ? c('copied') : `${c('copy')} ${d.instance}`}
                        onClick={() => {
                          copyText(d.instance).then(() => {
                            setCopied(d.instance)
                            window.setTimeout(() => setCopied((cur) => (cur === d.instance ? null : cur)), 1200)
                          }, (e: unknown) => {
                            // 剪贴板不可用（非 HTTPS / 权限被拒）时要说出来，不能看着像点了没反应。
                            toast.error(e instanceof Error && e.message ? e.message : translate(dialogsCopy, 'copyFailed'))
                          })
                        }}>
                        <HugeiconsIcon icon={copied === d.instance ? Tick02Icon : CopyIcon} strokeWidth={2} aria-hidden="true"
                          className={cn('size-3.5', copied === d.instance && 'text-success')} />
                      </Button>
                    </div>
                  ))}
                  {cluster.subject_count > cluster.subjects.length && (
                    <span className="font-mono text-11 text-muted-foreground">+{cluster.subject_count - cluster.subjects.length}</span>
                  )}
                </div>
              </Row>
              {cluster.summary && (
                <Row label={t('alertSummary')}>
                  <p className="text-muted-foreground">{cluster.summary}</p>
                </Row>
              )}
              <Row label={t('recommendation')}>
                <p className="text-fg-strong">{cluster.recommendation || (cluster.scored ? '—' : t('notScored'))}</p>
                {httpUrl(cluster.runbook_url) && (
                  <a href={httpUrl(cluster.runbook_url)} target="_blank" rel="noopener noreferrer" className="text-12 text-link hover:underline">{t('runbook')}</a>
                )}
              </Row>
              {/* 降噪：这组告警第一台设备上的接口抖动 / 重复告警（网络流）。 */}
              {cluster.subjects[0] && (
                <Row label={t('noiseLabel')}>
                  <NoisePanel instance={cluster.subjects[0].instance} />
                </Row>
              )}
              {cluster.is_likely_fp && cluster.fp_reason && (
                <Row label={t('likelyFp')}>
                  <p className="text-muted-foreground">{cluster.fp_reason}</p>
                </Row>
              )}
              <Row label={t('dispositionLabel')}>
                <div className="flex flex-wrap gap-1.5">
                  {STATUS_ORDER.map((s) => (
                    <Button
                      key={s}
                      size="sm"
                      variant={status === s ? 'default' : 'outline'}
                      aria-pressed={status === s}
                      onClick={() => onChangeStatus(cluster, s)}
                    >
                      {statusLabel(s)}
                    </Button>
                  ))}
                </div>
              </Row>
              <Row label={t('alertIdsLabel', { n: cluster.fingerprints.length })}>
                <div className="flex flex-wrap gap-1.5">
                  {cluster.fingerprints.slice(0, 40).map((id) => (
                    <code key={id} className="rounded-full bg-accent px-2 py-0.5 font-mono text-11 [box-shadow:var(--shadow-ring-light)]">{id}</code>
                  ))}
                  {cluster.fingerprints.length > 40 && (
                    <span className="font-mono text-11 text-muted-foreground">+{cluster.fingerprints.length - 40}</span>
                  )}
                </div>
              </Row>
            </div>

            <SheetFooter className="shrink-0 flex-row justify-end gap-2 border-t px-5 py-3">
              <GatedButton variant="outline" onClick={() => onSilence(cluster)} title={t('silenceTitle')}>
                <HugeiconsIcon icon={NotificationOff01Icon} strokeWidth={2} className="size-3.5" />
                {t('silence')}
              </GatedButton>
              <Button onClick={() => onInvestigate(cluster)}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('investigate')}
              </Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
