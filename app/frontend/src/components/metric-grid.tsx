// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { TradeDownIcon, TradeUpIcon } from '@hugeicons/core-free-icons'

import { Badge, type BadgeProps } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import { cn } from '@/lib/utils'

/*
 * 态势类页面顶上的指标格：左上图标、名称和一句说明，右上状态徽标，左下大数字，
 * 有时间序列的格子在右下画一排小竖条。
 */

export type MetricTone = 'destructive' | 'warning' | 'info' | 'success'

export interface MetricCardData {
  id: string
  icon: ReactNode
  title: string
  /** 名称下面的一句说明。 */
  detail: string
  value: string
  /** 竖条的颜色，默认 info。 */
  tone?: MetricTone
  /** 按时间排的计数；全是 0 时不画。 */
  sparkline?: number[]
  badge?: { tone: MetricTone; label: string; trend?: 'up' | 'down' }
}

/* 每种语气对应的徽标变体和竖条底色。 */
const TONES: Record<MetricTone, { badge: BadgeProps['variant']; bar: string }> = {
  destructive: { badge: 'destructive-light', bar: 'bg-destructive/30' },
  warning: { badge: 'warning-light', bar: 'bg-warning/30' },
  info: { badge: 'info-light', bar: 'bg-info/30' },
  success: { badge: 'success-light', bar: 'bg-success/30' },
}

/* 竖条最矮也留 16%，零值那一格仍看得出是一根条。 */
const MIN_BAR_PCT = 16
const TILE = '[--icon-tile-size:--spacing(9)] [--icon-tile-icon-size:--spacing(4)] [--icon-tile-radius:var(--radius-lg)]'
const ROW = 'flex justify-between gap-2'

export function MetricGrid({ cards, className }: { cards: MetricCardData[]; className?: string }) {
  const cells = cards.map((card) => <MetricCell key={card.id} {...card} />)
  return <div className={cn('grid sm:grid-cols-2 @5xl:grid-cols-4', 'gap-2 xl:gap-3', className)}>{cells}</div>
}

function MetricCell({ icon, title, detail, value, badge, sparkline, tone = 'info' }: MetricCardData) {
  const showBars = sparkline !== undefined && sparkline.some((n) => n > 0)
  return (
    <Frame>
      <FramePanel className={cn('flex flex-col justify-between', 'gap-3 min-h-28')}>
        <div className={cn(ROW, 'items-start')}>
          <Heading icon={icon} title={title} detail={detail} />
          {badge ? <TrendBadge {...badge} /> : null}
        </div>
        <div className={cn(ROW, 'items-end')}>
          <div className="tabular-nums text-xl font-semibold tracking-tight min-w-0">{value}</div>
          {showBars ? <Bars values={sparkline} bar={TONES[tone].bar} /> : null}
        </div>
      </FramePanel>
    </Frame>
  )
}

function Heading({ icon, title, detail }: Pick<MetricCardData, 'icon' | 'title' | 'detail'>) {
  return (
    <div className="flex items-start gap-3 min-w-0">
      <IconTile variant="elevated" className={TILE}>{icon}</IconTile>
      {/* 两行都单行截断，名称长了也不把徽标挤下去。 */}
      <p className="min-w-0 pt-0.5 *:block *:truncate">
        <span className="font-medium text-sm">{title}</span>
        <span className="text-muted-foreground text-xs">{detail}</span>
      </p>
    </div>
  )
}

function TrendBadge({ tone, label, trend }: NonNullable<MetricCardData['badge']>) {
  const arrow = trend === undefined ? null : trend === 'up' ? TradeUpIcon : TradeDownIcon
  return (
    <Badge variant={TONES[tone].badge}>
      {arrow && <HugeiconsIcon aria-hidden="true" className="size-3" icon={arrow} strokeWidth={2} />}
      {label}
    </Badge>
  )
}

function Bars({ values, bar }: { values: number[]; bar: string }) {
  const peak = Math.max(1, ...values)
  const height = (n: number) => `${Math.max(MIN_BAR_PCT, (n / peak) * 100)}%`
  return (
    <div aria-hidden="true" className="h-10 flex items-end gap-0.5">
      {values.map((n, i) => (
        <span key={i} style={{ height: height(n) }} className={cn(bar, 'rounded-full w-1')} />
      ))}
    </div>
  )
}
