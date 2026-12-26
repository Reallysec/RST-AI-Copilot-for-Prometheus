// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

/** 会话切换器和「最近的会话」里的一条。 */
export interface ThreadSummary {
  id: string
  title: string
  /** 最近一次提问的相对时间。 */
  updatedLabel: string
  recency: 'today' | 'earlier'
  /** 行上的小标签：上一轮失败、共几轮之类，没有就不画。 */
  note?: string
}

/** 空态的示例问题：卡上写人会怎么问，小字写它实际查什么。 */
export interface StarterQuestion {
  label: string
  hint?: string
  /** 没有 angles 时，点卡直接发这一句。 */
  text: string
  /** 同一个问题的几种具体问法，有就展开让人挑。 */
  angles?: string[]
  /** 让 AI 再想几种问法：逐条回调，全部给完才 resolve。 */
  suggest?: (existing: string[], onAngle: (text: string) => void) => Promise<void>
}

export interface StarterGroup {
  id: string
  label: string
  icon?: ReactNode
  questions: StarterQuestion[]
}
