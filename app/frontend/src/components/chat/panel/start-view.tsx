// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  ArrowDown01Icon, Cancel01Icon, CornerDownLeftIcon, Delete02Icon, Loading03Icon, MessageSquareIcon, SparklesIcon,
} from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Item } from '@/components/ui/item'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { componentsCopy } from '@/locales/components'
import type { StarterGroup, StarterQuestion, ThreadSummary } from './types'

/** 空态只列几条最近的会话，完整列表在页头的切换器里。 */
const RECENT_LIMIT = 4

const ANGLE_ROW = 'flex w-full items-center px-3 py-2.5 text-start text-sm hover:bg-accent/50'
const RETURN_ICON = (
  <HugeiconsIcon
    icon={CornerDownLeftIcon}
    strokeWidth={2}
    aria-hidden="true"
    className="size-4 shrink-0 opacity-40 transition-opacity group-hover/opt:opacity-100"
  />
)

/*
 * 还没提问时的首页，从上到下：现在有什么要处理（overview）→ 标题 → 提问框 →
 * 示例问题 → 最近的会话。打开产品先看到的应该是待处理的事，不是产品介绍。
 */
export function StartView({ heading, overview, askBox, groups, threads, onAsk, onDraft, onOpenThread, onDeleteThread }: {
  heading: string
  overview?: ReactNode
  askBox: ReactNode
  groups: StarterGroup[]
  threads: ThreadSummary[]
  onAsk: (question: string) => void
  /** 「自己写一句」：把这句放进提问框。 */
  onDraft: (text: string) => void
  onOpenThread: (id: string) => void
  onDeleteThread?: (id: string) => void
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="mx-auto flex min-h-full w-full max-w-2xl flex-col justify-center px-4 py-6 sm:px-6">
        {overview && <div className="mb-5">{overview}</div>}
        <h2 className="text-center text-2xl font-semibold tracking-tight text-balance">{heading}</h2>
        <div className="mt-5">{askBox}</div>
        <Starters groups={groups} onAsk={onAsk} onDraft={onDraft} />
        {threads.length > 0 && (
          <RecentThreads threads={threads.slice(0, RECENT_LIMIT)} onOpen={onOpenThread} onDelete={onDeleteThread} />
        )}
      </div>
    </div>
  )
}

function Starters({ groups, onAsk, onDraft }: {
  groups: StarterGroup[]
  onAsk: (question: string) => void
  onDraft: (text: string) => void
}) {
  const [groupId, setGroupId] = useState(groups[0]?.id)
  const [openText, setOpenText] = useState<string | null>(null)
  /* AI 补的问法按问题记、记在这一层：收起卡片、换一张再回来都还在，不用再花一次调用。 */
  const [suggested, setSuggested] = useState<Record<string, string[]>>({})
  /* 同一时间只想一个问题；在想的时候再点不会重复发请求。 */
  const [thinkingFor, setThinkingFor] = useState<string | null>(null)
  const [problem, setProblem] = useState<{ text: string; message: string } | null>(null)
  const t = useT(componentsCopy)

  const group = groups.find((g) => g.id === groupId) ?? groups[0]
  if (!group) return null
  const open = group.questions.find((q) => q.text === openText && q.angles)

  const suggest = async (q: StarterQuestion) => {
    if (!q.suggest || thinkingFor) return
    setThinkingFor(q.text)
    setProblem(null)
    let added = 0
    try {
      await q.suggest([...(q.angles ?? []), ...(suggested[q.text] ?? [])], (angle) => {
        added += 1
        setSuggested((all) => ({ ...all, [q.text]: [...(all[q.text] ?? []), angle] }))
      })
      if (added === 0) setProblem({ text: q.text, message: t('starterMoreAnglesNone') })
    } catch (e) {
      setProblem({ text: q.text, message: e instanceof Error ? e.message : String(e) })
    } finally {
      setThinkingFor(null)
    }
  }

  return (
    <>
      {/* 只有一组时没什么可切的，不画。 */}
      {groups.length > 1 && (
        <div className="mt-5 flex flex-wrap gap-2">
          {groups.map((g) => {
            const on = g.id === group.id
            return (
              <Button
                key={g.id}
                variant="outline"
                size="sm"
                aria-pressed={on}
                onClick={() => {
                  setGroupId(g.id)
                  setOpenText(null)
                }}
                className={cn(
                  'rounded-full font-normal transition-colors [&_svg]:size-3.5',
                  on ? 'border-foreground/20 bg-foreground/8 font-medium text-foreground' : 'text-muted-foreground hover:bg-foreground/5 hover:text-foreground',
                )}
              >
                {g.icon}
                {g.label}
              </Button>
            )
          })}
        </div>
      )}

      {/* 卡片比提问框那一列宽（lg 起两边各伸出 8rem），三列两行才不挤。 */}
      <div className={cn('grid gap-3 sm:grid-cols-3 lg:-mx-32', groups.length > 1 ? 'mt-5' : 'mt-3')}>
        {group.questions.map((q) => (
          <StarterCard
            key={q.text}
            question={q}
            expanded={q === open}
            onClick={() => (q.angles ? setOpenText((cur) => (cur === q.text ? null : q.text)) : onAsk(q.text))}
          />
        ))}
      </div>

      {open && (
        <Frame dense spacing="sm" className="mt-3 w-full lg:-mx-32 lg:w-auto">
          <FrameHeader className="flex-row items-center justify-between gap-3 py-2">
            <FrameTitle className="text-sm">{t('starterOptionsTitle', { question: open.label })}</FrameTitle>
            <Button variant="ghost" size="icon-sm" aria-label={t('starterOptionsClose')} onClick={() => setOpenText(null)}>
              <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} aria-hidden="true" className="size-3.5" />
            </Button>
          </FrameHeader>
          <FramePanel className="p-0">
            <ul className="divide-y divide-border">
              {(open.angles ?? []).map((angle) => (
                <li key={angle}>
                  <button type="button" className={cn(ANGLE_ROW, 'group/opt gap-3')} onClick={() => onAsk(angle)}>
                    <span className="min-w-0 flex-1 text-foreground">{angle}</span>
                    {RETURN_ICON}
                  </button>
                </li>
              ))}
              {(suggested[open.text] ?? []).map((angle) => (
                <li key={angle}>
                  {/* AI 给的只是一个角度，单独发出去缺主语，要接在原问题后面。 */}
                  <button
                    type="button"
                    className={cn(ANGLE_ROW, 'group/opt gap-3')}
                    onClick={() => onAsk(open.label + t('starterAngleJoin') + angle)}
                  >
                    <span className="min-w-0 flex-1 text-foreground">{angle}</span>
                    <Badge variant="info-light" size="xs">AI</Badge>
                    {RETURN_ICON}
                  </button>
                </li>
              ))}
              {open.suggest && (
                <li>
                  <button
                    type="button"
                    // 别的卡片发起的请求还在跑时也不能再发。
                    disabled={thinkingFor !== null}
                    onClick={() => void suggest(open)}
                    className={cn(ANGLE_ROW, 'gap-2 text-muted-foreground hover:text-foreground disabled:opacity-60')}
                  >
                    <HugeiconsIcon
                      icon={thinkingFor === open.text ? Loading03Icon : SparklesIcon}
                      strokeWidth={2}
                      aria-hidden="true"
                      className={cn('size-3.5 shrink-0', thinkingFor === open.text && 'animate-spin')}
                    />
                    <span className="min-w-0 flex-1">
                      {thinkingFor === open.text ? t('starterMoreAnglesBusy') : t('starterMoreAngles')}
                    </span>
                    {problem?.text === open.text && <span role="alert" className="text-xs text-destructive">{problem.message}</span>}
                  </button>
                </li>
              )}
              <li>
                <button
                  type="button"
                  className={cn(ANGLE_ROW, 'gap-3 text-muted-foreground hover:text-foreground')}
                  onClick={() => {
                    onDraft(open.label)
                    setOpenText(null)
                  }}
                >
                  <span className="min-w-0 flex-1">{t('starterOptionsCustom')}</span>
                </button>
              </li>
            </ul>
          </FramePanel>
        </Frame>
      )}
    </>
  )
}

/* 卡上大字是人会怎么问，小字是它实际去查什么。能展开的卡角标是向下的箭头，直接发的是回车。 */
function StarterCard({ question: q, expanded, onClick }: {
  question: StarterQuestion
  expanded: boolean
  onClick: () => void
}) {
  return (
    <Item
      variant="outline"
      render={<button type="button" />}
      aria-expanded={q.angles ? expanded : undefined}
      onClick={onClick}
      className={cn('group/prompt h-full items-start p-3 text-start hover:bg-accent/50', expanded && 'border-foreground/30 bg-accent/50')}
    >
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="text-sm/5 font-medium text-foreground">{q.label}</span>
        {q.hint && <span className="text-xs/4 text-muted-foreground">{q.hint}</span>}
      </span>
      <HugeiconsIcon
        icon={q.angles ? ArrowDown01Icon : CornerDownLeftIcon}
        strokeWidth={2}
        aria-hidden="true"
        className={cn(
          'mt-0.5 size-4 shrink-0 opacity-40 transition-all group-hover/prompt:opacity-100',
          expanded && 'rotate-180 opacity-100',
        )}
      />
    </Item>
  )
}

function RecentThreads({ threads, onOpen, onDelete }: {
  threads: ThreadSummary[]
  onOpen: (id: string) => void
  onDelete?: (id: string) => void
}) {
  const t = useT(componentsCopy)
  const c = useT(commonCopy)
  return (
    <div className="-mx-2 mt-6 flex flex-col gap-1.5">
      <h3 className="px-2 text-xs font-medium text-muted-foreground">{t('recentThreads')}</h3>
      <div className="flex flex-col">
        {threads.map((thread) => (
          // 删除挂在行尾，按钮不能套按钮，所以行是 div、主体和删除各是一个按钮。
          <div key={thread.id} className="group/thread flex items-center gap-1">
            <Button
              variant="ghost"
              onClick={() => onOpen(thread.id)}
              className="h-8 min-w-0 flex-1 justify-start gap-2.5 px-2 font-normal [&_svg]:size-3.5 [&_svg]:text-muted-foreground"
            >
              <HugeiconsIcon icon={MessageSquareIcon} strokeWidth={2} aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate text-start">{thread.title}</span>
              {thread.note && (
                <Badge variant="outline" size="sm" className="max-w-32 min-w-0 font-mono font-normal text-muted-foreground">
                  <span className="min-w-0 truncate">{thread.note}</span>
                </Badge>
              )}
              <span className="w-14 shrink-0 text-end text-xs text-muted-foreground tabular-nums">{thread.updatedLabel}</span>
            </Button>
            {onDelete && (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t('deleteThreadAria', { title: thread.title })}
                title={c('delete')}
                onClick={() => onDelete(thread.id)}
                // 悬停或聚焦到这一行时才显形。
                className="text-muted-foreground opacity-0 transition-opacity group-focus-within/thread:opacity-100 group-hover/thread:opacity-100 hover:text-destructive focus-visible:opacity-100"
              >
                <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} aria-hidden="true" className="size-3.5" />
              </Button>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
