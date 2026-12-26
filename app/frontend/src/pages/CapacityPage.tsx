// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Loading03Icon, RefreshCwIcon } from '@hugeicons/core-free-icons'
import { CartesianGrid, Line, LineChart, ReferenceLine, XAxis, YAxis } from 'recharts'

import { type ApiError } from '@/lib/api'
import { networkApi, type CapacityItem, type CapacityReport } from '@/lib/networkApi'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { Busy } from '@/components/network/shared'
import { duration, formatCapacityValue } from '@/lib/networkFormat'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { usePreviewFeature, useUpgradeGuard } from '@/lib/feature-preview'
import { Button } from '@/components/ui/button'
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/*
 * 容量预测：按当前线性趋势，链路带宽、防火墙会话、CPU/内存/温度什么时候到阈值。
 * 拟合在 Prometheus 里做（predict_linear + deriv 走同一个子查询），这里只排序和画图。
 * 图上实线是窗口内的实际值，虚线从「拟合的当前值」按斜率外推到阈值那一刻。
 */

const WINDOWS = ['1h', '6h', '1d', '7d'] as const
const HORIZONS = [7, 30, 90] as const

function target(i: CapacityItem): string {
  return i.kind === 'link'
    ? `${i.instance} ${i.ifName ?? ''}${i.direction ? ` · ${i.direction}` : ''}`
    : i.instance
}

const itemKey = (i: CapacityItem) => `${i.kind}|${i.instance}|${i.ifIndex ?? ''}|${i.direction ?? ''}`

export function CapacityPage() {
  const t = useT(networkCopy)
  const [fitWindow, setFitWindow] = useState<string>('6h')
  const [horizon, setHorizon] = useState<number>(30)
  const [report, setReport] = useState<CapacityReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<CapacityItem | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const r = await networkApi.capacity(fitWindow, horizon)
      setReport(r)
      setSelected((prev) => r.items.find((i) => prev && itemKey(i) === itemKey(prev)) ?? r.items[0] ?? null)
    } catch (e) {
      setError((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [fitWindow, horizon, t])

  // 预览（许可不含容量预测）时不自动发请求，页头横幅说明怎么解锁。
  const preview = usePreviewFeature()
  const blocked = useUpgradeGuard()
  useEffect(() => {
    if (preview) { setLoading(false); return }
    void load()
  }, [load, preview])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('capTitle')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select value={fitWindow} onValueChange={(v) => setFitWindow(String(v))}>
              <SelectTrigger aria-label={t('capWindow')}>
                <SelectValue>{(v) => `${t('capWindow')} ${String(v)}`}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {WINDOWS.map((w) => <SelectItem key={w} value={w}>{w}</SelectItem>)}
              </SelectContent>
            </Select>
            <Select value={String(horizon)} onValueChange={(v) => setHorizon(Number(v))}>
              <SelectTrigger aria-label={t('capHorizon')}>
                <SelectValue>{(v) => t('capHorizonDays', { n: String(v) })}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {HORIZONS.map((h) => <SelectItem key={h} value={String(h)}>{t('capHorizonDays', { n: h })}</SelectItem>)}
              </SelectContent>
            </Select>
            <Button onClick={() => blocked() || void load()} disabled={loading}>
              <HugeiconsIcon icon={loading ? Loading03Icon : RefreshCwIcon} strokeWidth={2} className={cn('size-4', loading && 'animate-spin')} />
              {t('refresh')}
            </Button>
          </div>
        }
      />
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {!report && loading && <Busy />}
      {report && report.sessions_without_capacity.length > 0 && (
        <Alert>
          <AlertDescription>{t('capNoCapacity', { list: report.sessions_without_capacity.join(', ') })}</AlertDescription>
        </Alert>
      )}
      {report && (
        <div className="grid gap-3 @5xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <Frame spacing="sm">
            <FramePanel className="p-0">
              {report.items.length === 0 ? (
                <p className="p-4 text-sm text-muted-foreground">{t('capEmpty')}</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('capColTarget')}</TableHead>
                      <TableHead className="text-right">{t('capColCurrent')}</TableHead>
                      <TableHead className="text-right">{t('capColThreshold')}</TableHead>
                      <TableHead className="text-right">{t('capColSlope')}</TableHead>
                      <TableHead className="text-right">{t('capColEta')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {report.items.map((i) => {
                      const isSel = !!selected && itemKey(selected) === itemKey(i)
                      return (
                      <TableRow
                        key={itemKey(i)}
                        data-state={isSel ? 'selected' : undefined}
                        className="cursor-pointer"
                        onClick={() => setSelected(i)}
                      >
                        {/* 数字列按内容取宽，剩下的都给对象：长接口名折行，描述截断，最后一列不会被挤出去。 */}
                        <TableCell className="w-full max-w-0 min-w-40 whitespace-normal">
                          <span className="block text-xs text-muted-foreground">{t(`capKind_${i.kind}` as NetworkKey)}</span>
                          {/* 整行可点只照顾了鼠标；目标名做成按钮，键盘和读屏也能选中，选中态进 aria-pressed。 */}
                          <button
                            type="button"
                            aria-pressed={isSel}
                            className="max-w-full rounded-sm text-left font-medium break-words outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
                            onClick={(e) => { e.stopPropagation(); setSelected(i) }}
                          >
                            {target(i)}
                          </button>
                          {i.ifAlias ? <span className="block truncate text-xs text-muted-foreground" title={i.ifAlias}>{i.ifAlias}</span> : null}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{formatCapacityValue(i.kind, i.current)}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatCapacityValue(i.kind, i.threshold)}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          {t('capPerHour', { v: formatCapacityValue(i.kind, i.slope_per_hour) })}
                        </TableCell>
                        <TableCell className="text-right font-medium tabular-nums">{duration(t, i.seconds_to_threshold)}</TableCell>
                      </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              )}
            </FramePanel>
          </Frame>
          <ForecastChart item={selected} fitWindow={report.window} />
        </div>
      )}
    </div>
  )
}

function ForecastChart({ item, fitWindow }: { item: CapacityItem | null; fitWindow: string }) {
  const t = useT(networkCopy)
  const [points, setPoints] = useState<[number, number][]>([])

  useEffect(() => {
    let live = true
    setPoints([])
    if (item) {
      networkApi.capacityHistory(item, fitWindow).then((r) => live && setPoints(r.points)).catch(() => live && setPoints([]))
    }
    return () => {
      live = false
    }
  }, [item, fitWindow])

  const config: ChartConfig = {
    actual: { label: t('capSeriesActual'), color: 'var(--chart-1)' },
    projected: { label: t('capSeriesProjected'), color: 'var(--chart-2)' },
  }

  const data: { ts: number; actual?: number; projected?: number }[] = item
    ? [
        ...points.map(([ts, v]) => ({ ts: ts * 1000, actual: v })),
        { ts: (item.eta - item.seconds_to_threshold) * 1000, projected: item.current },
        { ts: item.eta * 1000, projected: Math.max(item.threshold, item.current) },
      ].sort((a, b) => a.ts - b.ts)
    : []

  const fmtTime = (ms: number) => {
    const d = new Date(ms)
    return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }

  return (
    <Frame spacing="sm">
      <FrameHeader>
        <FrameTitle className="text-xs">
          {t('capChartTitle')}
          {item ? <span className="font-normal text-muted-foreground"> · {target(item)}</span> : null}
        </FrameTitle>
      </FrameHeader>
      <FramePanel>
        {!item ? (
          <p className="text-sm text-muted-foreground">{t('capChartHint')}</p>
        ) : (
          <ChartContainer config={config} className="aspect-auto h-64 w-full">
            <LineChart data={data} margin={{ left: 4, right: 12, top: 8, bottom: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="ts" type="number" scale="time" domain={['dataMin', 'dataMax']} tickFormatter={fmtTime} minTickGap={40} />
              <YAxis width={56} tickFormatter={(v: number) => formatCapacityValue(item.kind, v)} />
              <ReferenceLine y={item.threshold} stroke="var(--destructive)" strokeDasharray="4 4" />
              <ChartTooltip
                content={<ChartTooltipContent labelFormatter={(_, p) => fmtTime(Number(p?.[0]?.payload?.ts))} formatter={(v) => formatCapacityValue(item.kind, Number(v))} />}
              />
              <Line dataKey="actual" stroke="var(--color-actual)" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
              <Line dataKey="projected" stroke="var(--color-projected)" strokeDasharray="6 4" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
              {/* 图例说清实线 / 虚线各是什么，原来靠一句提示文字交代虚线的含义。 */}
              <ChartLegend content={<ChartLegendContent />} />
            </LineChart>
          </ChartContainer>
        )}
      </FramePanel>
    </Frame>
  )
}
