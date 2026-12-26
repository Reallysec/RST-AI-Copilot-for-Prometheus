// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { Frame, FramePanel } from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import { cn } from '@/lib/utils'

/*
 * 一块面板分成几格的摘要：每格一个带底色的图标、一行标题、一句说明。
 * 标题可以是纯文字，也可以是链接。
 */
export interface SummaryCardData {
  id: string
  title: ReactNode
  description: ReactNode
  icon: ReactNode
  /** 图标底色，如 `bg-primary`、`bg-destructive`、`bg-success`、`bg-warning`。 */
  iconBg: string
}

export function SummaryCards({ cards, className }: { cards: SummaryCardData[]; className?: string }) {
  const wide = cards.length === 3 ? '@4xl:grid-cols-3' : '@4xl:grid-cols-4'
  return (
    <Frame className={cn('@container w-full', className)}>
      <div className={cn('grid gap-1 @2xl:grid-cols-2', wide)}>
        {cards.map(({ id, icon, iconBg, title, description }) => (
          <FramePanel key={id}>
            <IconTile
              variant="elevated"
              className={cn(
                'mb-3.5 flex [--icon-tile-icon-size:--spacing(4)] [--icon-tile-radius:var(--radius-lg)] [--icon-tile-size:--spacing(9)] [&_svg]:text-white',
                iconBg,
              )}
            >
              {icon}
            </IconTile>
            <div className="text-sm leading-tight font-medium">{title}</div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">{description}</p>
          </FramePanel>
        ))}
      </div>
    </Frame>
  )
}
