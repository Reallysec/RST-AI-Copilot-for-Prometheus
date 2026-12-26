// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useId, useState, type ReactNode } from 'react'
import { Area, AreaChart, XAxis, YAxis } from 'recharts'

import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import { ChartContainer, ChartTooltip, type ChartConfig } from '@/components/ui/chart'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { translate, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/*
 * 一段时间里的走势：卡头是标题和（可选的）时间范围，下面一排关键数字，再下面
 * 一张面积图。时间范围就是这张图的筛选，所以放在图的卡头上，而不是另起一个下拉。
 */

export type TrendStat = {
  id: string
  label: string
  value: string
  /** 数字后面的小字，如单位。 */
  note?: string
  tone?: 'default' | 'destructive'
  icon: ReactNode
}

export type TrendPoint = { period: string; value: number }

/* 图的高度要写死：只给 min-height 时 recharts 量到 0，什么都不画。 */
const CHART_HEIGHT = 'h-[220px]'
const GROW_MS = 850

export function TrendCard({
  title, tabs = [], activeTab, onTabChange, stats = [], points, valueLabel, empty, className,
}: {
  title: string
  tabs?: { value: string; label: string }[]
  activeTab?: string
  onTabChange?: (value: string) => void
  /** 同一屏别处已经有这些数时不传。 */
  stats?: TrendStat[]
  points: TrendPoint[]
  /** 浮层里数字后面的单位。 */
  valueLabel: string
  /** 窗口里没有数据时，在图的位置显示。 */
  empty?: ReactNode
  className?: string
}) {
  const withTabs = tabs.length > 0
  return (
    // min-w-0：手机上时间范围标签会把卡撑得比屏幕宽，多出来的部分被裁掉。
    <Frame dense className={cn('w-full min-w-0', className)}>
      <FrameHeader
        className={
          withTabs
            ? 'flex-row flex-wrap items-center justify-between gap-3 pb-[calc(var(--frame-panel-header-py)+2px)]'
            : 'gap-0.5'
        }
      >
        <FrameTitle className="text-balance">{title}</FrameTitle>
        {withTabs && (
          <Tabs value={activeTab} onValueChange={(v) => onTabChange?.(String(v))} className="shrink-0 pt-0.5">
            <TabsList>
              {tabs.map((tab) => (
                <TabsTrigger key={tab.value} value={tab.value} className="px-3.5">
                  {tab.label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        )}
      </FrameHeader>

      <FramePanel className="flex flex-1 flex-col gap-2.5">
        {stats.length > 0 && (
          <div className="flex flex-wrap items-center gap-x-10 gap-y-4">
            {stats.map((stat) => (
              <StatTile key={stat.id} stat={stat} />
            ))}
          </div>
        )}
        {points.length > 0 ? (
          <GrowingArea points={points} unit={valueLabel} />
        ) : (
          <div className={cn('flex items-center justify-center text-sm text-muted-foreground', CHART_HEIGHT)}>
            {empty ?? translate(componentsCopy, 'chartEmpty')}
          </div>
        )}
      </FramePanel>
    </Frame>
  )
}

function StatTile({ stat }: { stat: TrendStat }) {
  return (
    <div className="flex items-center gap-3">
      <IconTile
        variant="elevated"
        className="[--icon-tile-icon-size:--spacing(4)] [--icon-tile-radius:var(--radius-lg)] [--icon-tile-size:--spacing(10.5)]"
      >
        {stat.icon}
      </IconTile>
      <div className="space-y-px">
        <div className="text-sm text-muted-foreground">{stat.label}</div>
        <div className="flex items-center gap-2">
          <span className={cn('text-base font-semibold tabular-nums', stat.tone === 'destructive' && 'text-destructive')}>
            {stat.value}
          </span>
          {stat.note && <span className="text-sm text-muted-foreground">{stat.note}</span>}
        </div>
      </div>
    </div>
  )
}

/* 先把整条线压在 0 上画出来，下一帧再换成真数据，线就从横轴长上去。 */
function GrowingArea({ points, unit }: { points: TrendPoint[]; unit: string }) {
  const fillId = useId().replace(/:/g, '')
  // 新数据进来的那一帧先画平线，下一帧才交给 recharts 动画。
  const [grown, setGrown] = useState<TrendPoint[] | null>(null)
  const data = grown === points ? points : points.map((p) => ({ ...p, value: 0 }))

  useEffect(() => {
    const raf = requestAnimationFrame(() => setGrown(points))
    return () => cancelAnimationFrame(raf)
  }, [points])

  const config: ChartConfig = { value: { label: unit, color: 'var(--color-primary)' } }

  return (
    <ChartContainer config={config} className={cn('w-full', CHART_HEIGHT)}>
      <AreaChart data={data} margin={{ top: 5, right: 5, bottom: 5, left: 5 }}>
        <defs>
          <linearGradient id={fillId} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--color-value)" stopOpacity={0.3} />
            <stop offset="100%" stopColor="var(--color-value)" stopOpacity={0.05} />
          </linearGradient>
        </defs>
        <XAxis
          dataKey="period"
          tickLine={false}
          axisLine={false}
          tickMargin={8}
          minTickGap={24}
          tick={{ fontSize: 12, fill: 'var(--color-muted-foreground)' }}
        />
        <YAxis hide />
        <ChartTooltip content={<PointTip unit={unit} />} />
        <Area
          dataKey="value"
          type="monotone"
          stroke="var(--color-value)"
          strokeWidth={2}
          fill={`url(#${fillId})`}
          dot={false}
          activeDot={{ r: 5, fill: 'var(--color-value)', stroke: 'var(--color-background)', strokeWidth: 2 }}
          isAnimationActive
          animationBegin={0}
          animationDuration={GROW_MS}
          animationEasing="ease-out"
        />
      </AreaChart>
    </ChartContainer>
  )
}

function PointTip({ active, payload, label, unit }: {
  active?: boolean
  payload?: { value: number }[]
  label?: string
  unit: string
}) {
  const point = active ? payload?.[0] : undefined
  if (!point) return null
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-popover-foreground shadow-md">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-sm font-medium tabular-nums">
        {point.value.toLocaleString(uiLocale())} {unit}
      </p>
    </div>
  )
}
