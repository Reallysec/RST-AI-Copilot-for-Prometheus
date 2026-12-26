// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Pie, PieChart } from 'recharts'

import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { translate, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/*
 * 占比环和旁边的明细：环中间写总数，明细逐项写数量和占比。时间范围由所在页面
 * 统一选，这张卡自己不带筛选。
 */

export type DonutSlice = {
  key: string
  name: string
  count: number
  /** 自带语义色的类别（如严重度）在这里指定；不给就按顺序取图表色。 */
  color?: string
}

type Painted = DonutSlice & { fill: string; share: number }

/** 环的外径（px），和 size-[8.25rem] 一致。 */
const RING = 132
/* 写全名：Tailwind 只输出源码里出现过完整名字的主题变量，拼出来的名字构建后可能不存在。 */
const PALETTE = [
  'var(--color-chart-1)',
  'var(--color-chart-2)',
  'var(--color-chart-3)',
  'var(--color-chart-4)',
  'var(--color-chart-5)',
]

const num = (n: number) => n.toLocaleString(uiLocale())

function paint(slices: DonutSlice[], total: number): Painted[] {
  return slices.map((slice, i) => ({
    ...slice,
    fill: slice.color ?? PALETTE[i % PALETTE.length],
    share: total > 0 ? Math.round((100 * slice.count) / total) : 0,
  }))
}

export function MixDonut({
  title, centerLabel, slices, emptyText = translate(componentsCopy, 'chartEmpty'), className,
}: {
  title: string
  /** 环中间总数上方的小字。 */
  centerLabel: string
  slices: DonutSlice[]
  emptyText?: string
  className?: string
}) {
  let total = 0
  for (const s of slices) total += s.count
  const painted = paint(slices, total)

  const body =
    total > 0 ? (
      <div className={cn('grid gap-6', '@sm:items-center @sm:grid-cols-[8.25rem_minmax(0,1fr)]')}>
        <Ring
          slices={painted}
          ariaLabel={translate(componentsCopy, 'donutTotalAria', { title, total })}
          caption={centerLabel}
          total={total}
        />
        <Legend slices={painted} />
      </div>
    ) : (
      <p className="text-sm text-muted-foreground text-center py-10">{emptyText}</p>
    )

  return (
    <Frame dense className={cn('w-full min-w-0 @container', className)}>
      <FrameHeader className="gap-0.5">
        <FrameTitle className="text-balance">{title}</FrameTitle>
      </FrameHeader>
      <FramePanel className={cn('flex flex-col flex-1', 'gap-2.5')}>{body}</FramePanel>
    </Frame>
  )
}

const DOT = cn('size-3 shrink-0 rounded-full', 'shadow-sm border-2 border-background')
const LEGEND_ROW = cn('grid items-center gap-3 py-2', 'grid-cols-[minmax(0,1fr)_auto_auto]')

function Legend({ slices }: { slices: Painted[] }) {
  return (
    <ul className="flex flex-col flex-1 min-w-0 divide-y">
      {slices.map(({ key, name, count, fill, share }) => (
        <li key={key} className={LEGEND_ROW}>
          <span className="flex items-center gap-2.5 min-w-0">
            <span aria-hidden="true" style={{ background: fill }} className={DOT} />
            <span className="font-medium text-sm truncate">{name}</span>
          </span>
          <span className="tabular-nums font-medium text-sm">{num(count)}</span>
          <span className="tabular-nums text-right w-10 text-xs text-muted-foreground/70">{share}%</span>
        </li>
      ))}
    </ul>
  )
}

const HOLE = cn(
  'flex flex-col items-center justify-center size-[5.25rem]',
  'rounded-full bg-background/90 border border-dashed border-border/70',
)

/* 从左上 130° 起顺时针画满一圈，缺口朝下偏左。中间的总数是叠在图上的一层，不进 SVG。 */
function Ring({ slices, ariaLabel, caption, total }: {
  slices: Painted[]
  ariaLabel: string
  caption: string
  total: number
}) {
  /* 不放 color：ChartContainer 会据此写 --color-<key>，key 为 warning 时就成了引用自己，扇区变黑。
     颜色由数据里的 fill 给。 */
  const config = Object.fromEntries(slices.map((s) => [s.key, { label: s.name }])) satisfies ChartConfig

  return (
    <div className="shrink-0 relative size-[8.25rem]">
      <ChartContainer
        aria-label={ariaLabel}
        config={config}
        className="size-[8.25rem] aspect-square"
        initialDimension={{ width: RING, height: RING }}
      >
        <PieChart margin={{ left: 2, right: 2, top: 2, bottom: 2 }}>
          <Pie
            data={slices}
            nameKey="name"
            dataKey="count"
            innerRadius={47}
            outerRadius={62}
            startAngle={130}
            endAngle={-230}
            paddingAngle={1}
            cornerRadius={3}
            strokeWidth={2}
            stroke="var(--color-background)"
          />
          <ChartTooltip content={<ChartTooltipContent nameKey="name" hideLabel />} cursor={false} />
        </PieChart>
      </ChartContainer>
      <div aria-hidden="true" className="absolute inset-0 grid place-items-center pointer-events-none">
        <div className={HOLE}>
          <span className="text-xs text-muted-foreground/70">{caption}</span>
          <span className="tabular-nums text-sm font-semibold mt-0.5">{num(total)}</span>
        </div>
      </div>
    </div>
  )
}
