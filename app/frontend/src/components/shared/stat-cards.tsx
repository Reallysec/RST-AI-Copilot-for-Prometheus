// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { HintTip } from '@/components/hint-tip'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Separator } from '@/components/ui/separator'
import { cn } from '@/lib/utils'

/*
 * 一排指标卡，每个数一张卡：卡头写名称和一枚灰色图标，卡身是大数字、一条分隔线、
 * 下面一到两行说明。要先看的那一格只给图标上色，不铺色块。
 */
export type StatCard = {
  title: string
  value: string
  /** 第一行说明：这一格数的是什么。 */
  label?: string
  /** 第二行说明，没有就不占位。 */
  hint?: ReactNode
  /** 数字后面的淡色部分，如「%」「 / 291」。 */
  valueSuffix?: string
  /** 统计口径这类隐含行为，挂成标题旁的问号。 */
  titleHint?: string
  badge?: { label: string; variant: BadgeProps['variant'] }
  /** 没有天然图标的指标不必硬配一个。 */
  icon?: ReactNode
  tone?: 'destructive' | 'warning'
}

const ICON_TONE = {
  destructive: '[&_svg]:text-destructive',
  warning: '[&_svg]:text-warning',
} as const

/* 列数跟着卡数走：三张卡在窄一点的容器里不该排成 2 + 1。 */
const GRID_COLUMNS = ['', '', '@2xl:grid-cols-2', '@md:grid-cols-2 @xl:grid-cols-3', '@2xl:grid-cols-2 @4xl:grid-cols-4']

export function StatCards({
  cards,
  quietTitles = true,
  columns,
  className,
}: {
  cards: StatCard[]
  /** 不按卡数自动排列时，直接给列数的类。 */
  columns?: string
  /** 标题比正式卡片的标题弱一档；单独成区的概览（AI 运维）用正常标题。 */
  quietTitles?: boolean
  className?: string
}) {
  return (
    <div
      className={cn(
        '@container grid w-full items-stretch auto-rows-fr gap-6',
        columns ?? GRID_COLUMNS[Math.min(cards.length, 4)],
        className,
      )}
    >
      {cards.map((card) => (
        <StatCardView key={card.title} card={card} quietTitle={quietTitles} />
      ))}
    </div>
  )
}

function StatCardView({ card, quietTitle }: { card: StatCard; quietTitle: boolean }) {
  const notes = [card.label, card.hint].filter(Boolean)
  return (
    <Frame dense className="h-full min-w-0">
      {/* flex-wrap 不能省：窄卡里标题是唯一能缩的，不换行就会被图标挤扁。 */}
      <FrameHeader className="flex-row flex-wrap items-center justify-between gap-3 pb-[calc(var(--frame-panel-header-py)+2px)]">
        <FrameTitle className={cn(quietTitle ? 'font-medium text-foreground/70' : 'flex items-center gap-1.5 text-balance')}>
          {card.title}
          {card.titleHint && <HintTip text={card.titleHint} />}
        </FrameTitle>
        {card.icon && (
          <span className={cn('[&_svg]:size-4', card.tone ? ICON_TONE[card.tone] : '[&_svg]:text-muted-foreground')}>
            {card.icon}
          </span>
        )}
      </FrameHeader>
      <FramePanel className="flex flex-1 flex-col gap-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="text-2xl font-medium tracking-tight text-foreground tabular-nums">
            {card.value}
            {card.valueSuffix && <span className="font-medium text-muted-foreground/40">{card.valueSuffix}</span>}
          </span>
          {card.badge && <Badge variant={card.badge.variant}>{card.badge.label}</Badge>}
        </div>
        <Separator />
        <div className="space-y-1 text-xs text-muted-foreground">
          {notes.map((note, i) => (
            <div key={i}>{note}</div>
          ))}
        </div>
      </FramePanel>
    </Frame>
  )
}
