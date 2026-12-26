// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { CopyIcon, PlusIcon, SparklesIcon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { Badge } from '@/components/reui/badge'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { copyText } from '@/lib/clipboard'
import { NEW_QUERY_EVENT } from '@/lib/history'
import { useT } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'
import { componentsCopy } from '@/locales/components'
import { AskBox } from './ask-box'
import { StartView } from './start-view'
import { ThreadMenu } from './thread-menu'
import type { StarterGroup, ThreadSummary } from './types'

/** 回答那一侧在读屏里的名字。 */
const ASSISTANT_NAME = 'Copilot'

/*
 * 智能查询的外观：页头（会话切换、新会话）、一问一答、提问框。状态全在 ChatPage，
 * 这里只管摆放。整页滚动，没有自己的滚动区；还没提问时换成 StartView，提问框
 * 挪到标题下面。
 */
export function ChatPanel({
  turns, answers, busy, activity, title, threads, activeThreadId, starters, heading, overview,
  tools, placeholder, note, viewerName, onAsk, onStop, onNew, onOpenThread, onDeleteThread,
}: {
  turns: { id: string; question: string }[]
  /** 和 turns 一一对应的回答卡。 */
  answers: ReactNode[]
  busy: boolean
  /** 正在做什么：写在切换器里当前会话那一行，也念给读屏。 */
  activity: string
  title: string
  threads: ThreadSummary[]
  activeThreadId: string | null
  starters: StarterGroup[]
  heading: string
  overview?: ReactNode
  /** 提问框上方那条带里的控件。 */
  tools?: ReactNode
  placeholder?: string
  note?: ReactNode
  /** 提问一侧的头像字和读屏名。 */
  viewerName: string
  onAsk: (question: string) => void
  onStop: () => void
  onNew: () => void
  onOpenThread: (id: string) => void
  onDeleteThread?: (id: string) => void
}) {
  const t = useT(componentsCopy)
  // 输入框里的字放在这一层：空态和对话里的提问框不是同一个元素，换位置不能丢字。
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const empty = turns.length === 0
  useFollowBottom(turns.length)

  // 换会话时清掉没发出去的字，免得一句话带进别的会话。
  const startNew = () => {
    setDraft('')
    onNew()
  }
  const openThread = (id: string) => {
    if (id !== activeThreadId) setDraft('')
    onOpenThread(id)
  }
  // 命令面板开新会话不经过上面的按钮，ChatPage 听的是同一个事件。
  useEffect(() => {
    const clear = () => setDraft('')
    window.addEventListener(NEW_QUERY_EVENT, clear)
    return () => window.removeEventListener(NEW_QUERY_EVENT, clear)
  }, [])

  const askBox = (
    <AskBox
      busy={busy}
      placeholder={placeholder}
      note={note}
      tools={tools}
      text={draft}
      inputRef={inputRef}
      onTextChange={setDraft}
      onAsk={onAsk}
      onStop={onStop}
    />
  )

  return (
    <TooltipProvider>
      <div className="flex min-h-full w-full flex-1 flex-col bg-background text-foreground">
        {/* 页头浮在对话上面，滚过去的内容在它下面变模糊。 */}
        <header className="sticky top-(--header-height) z-10 flex h-14 shrink-0 items-center gap-2 bg-background/70 px-3 backdrop-blur-md supports-backdrop-filter:bg-background/60 after:pointer-events-none after:absolute after:inset-x-0 after:top-full after:h-6 after:bg-gradient-to-b after:from-background after:to-transparent sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <ThreadMenu
              title={title}
              threads={threads}
              activeId={activeThreadId}
              busy={busy}
              activity={activity}
              onOpen={openThread}
            />
            {/* 窄屏这里放不下，对话顶上另有一份。 */}
            {busy && (
              <Badge variant="primary-light" size="sm" className="shrink-0 max-md:hidden">
                {t('inProgress')}
              </Badge>
            )}
          </div>
          <Tooltip>
            <TooltipTrigger render={<Button variant="ghost" size="icon-sm" aria-label={t('newThreadAria')} onClick={startNew} />}>
              <HugeiconsIcon icon={PlusIcon} strokeWidth={2} aria-hidden="true" />
            </TooltipTrigger>
            <TooltipContent>{t('newThreadAria')}</TooltipContent>
          </Tooltip>
        </header>

        <div className="flex min-h-0 flex-1 flex-col">
          {empty ? (
            <StartView
              heading={heading}
              overview={overview}
              askBox={askBox}
              groups={starters}
              threads={threads}
              onAsk={onAsk}
              onDraft={(text) => {
                setDraft(text)
                requestAnimationFrame(() => {
                  const el = inputRef.current
                  el?.focus()
                  el?.setSelectionRange(text.length, text.length)
                })
              }}
              onOpenThread={openThread}
              onDeleteThread={onDeleteThread}
            />
          ) : (
            <>
              <Transcript turns={turns} answers={answers} busy={busy} title={title} viewerName={viewerName} />
              <div className="shrink-0 px-3 pb-4 sm:px-4">{askBox}</div>
            </>
          )}
        </div>
        <p role="status" aria-live="polite" className="sr-only">{busy ? activity : ''}</p>
      </div>
    </TooltipProvider>
  )
}

function Transcript({ turns, answers, busy, title, viewerName }: {
  turns: { id: string; question: string }[]
  answers: ReactNode[]
  busy: boolean
  title: string
  viewerName: string
}) {
  const t = useT(componentsCopy)
  // 回答里有多列的结果表，所以对话列比首页宽。
  return (
    <div aria-busy={busy} className="mx-auto flex w-full max-w-6xl min-w-0 flex-1 flex-col gap-6 px-4 py-6 sm:px-6">
      {/* 窄屏页头放不下标题，挪到对话最上面。外面这层在桌面上也占一格，对话和页头之间的距离靠它。 */}
      <div>
        <div className="flex items-center gap-2 md:hidden">
          <h1 className="min-w-0 flex-1 truncate text-base font-semibold tracking-tight">{title}</h1>
          {busy && <Badge variant="primary-light" size="sm">{t('inProgress')}</Badge>}
        </div>
      </div>
      {turns.map((turn, i) => (
        <Fragment key={turn.id}>
          <FadeIn>
            <Question text={turn.question} who={viewerName} />
          </FadeIn>
          <FadeIn>
            <Answer>{answers[i]}</Answer>
          </FadeIn>
        </Fragment>
      ))}
    </div>
  )
}

/* 只淡入不位移：位移会让跟随底部的那次测量算错。 */
function FadeIn({ children }: { children: ReactNode }) {
  return <div className="animate-in duration-300 ease-out fade-in-0 motion-reduce:animate-none">{children}</div>
}

const HOVER_ROW =
  'pointer-events-none flex items-center gap-0.5 opacity-0 transition-opacity group-hover/turn:pointer-events-auto group-hover/turn:opacity-100 focus-within:pointer-events-auto focus-within:opacity-100 max-md:pointer-events-auto max-md:opacity-100'

/* 提问在右，头像贴着气泡底边；下面一行悬停才出现的「复制」。 */
function Question({ text, who }: { text: string; who: string }) {
  const c = useT(commonCopy)
  const t = useT(componentsCopy)
  const copy = () =>
    copyText(text).then(
      () => toast(c('copied')),
      () => toast.error(t('copyFailed')),
    )
  return (
    <div role="group" aria-label={who} className="group/turn relative flex w-full min-w-0 flex-row-reverse gap-2 text-sm">
      <Avatar className="-translate-y-8 self-end bg-muted">
        <AvatarFallback className="text-xs">{who}</AvatarFallback>
      </Avatar>
      <div className="flex w-full min-w-0 flex-col items-end gap-1 wrap-break-word">
        <div className="flex max-w-[80%] min-w-0 flex-col">
          <div className="w-fit max-w-full min-w-0 self-end overflow-hidden rounded-xl border border-transparent bg-muted px-3 py-2 text-sm leading-relaxed wrap-break-word">
            <InlineCode text={text} />
          </div>
        </div>
        <div className="flex h-6 min-w-0 items-center gap-0.5 text-xs font-medium text-muted-foreground">
          <span className={HOVER_ROW}>
            <Button variant="ghost" size="icon-xs" aria-label={c('copy')} onClick={() => void copy()}>
              <HugeiconsIcon icon={CopyIcon} strokeWidth={2} aria-hidden="true" />
            </Button>
          </span>
        </div>
      </div>
    </div>
  )
}

/* 回答在左，头像对齐顶端。 */
function Answer({ children }: { children: ReactNode }) {
  return (
    <div role="group" aria-label={ASSISTANT_NAME} className="relative flex w-full min-w-0 gap-2 text-sm">
      <Avatar className="self-start bg-muted">
        <AvatarFallback className="bg-primary/10 text-xs text-primary">
          <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" className="size-3.5" />
        </AvatarFallback>
      </Avatar>
      {/* 不裁剪：回答卡的边线正好压在边缘上，裁掉会只剩半条。 */}
      <div className="flex w-full min-w-0 flex-col">
        <div className="w-fit max-w-full min-w-0 space-y-3 rounded-xl border border-transparent text-sm leading-relaxed wrap-break-word">{children}</div>
      </div>
    </div>
  )
}

/* 反引号里的字按代码画。按单个反引号切，不要求成对。 */
function InlineCode({ text }: { text: string }) {
  return (
    <p className="whitespace-pre-wrap">
      {text.split('`').map((piece, i) =>
        i % 2 === 1 ? (
          <code key={i} className="rounded-sm bg-muted px-1 py-0.5 font-mono text-[0.85em]">{piece}</code>
        ) : (
          piece
        ),
      )}
    </p>
  )
}

/*
 * 回答在变长时让页面停在底部，前提是人本来就在底部附近；往上翻了就不再拉回来。
 * 发新问题时总是到底。首页（0 轮）不跟，否则矮屏上一进来就看不到标题。
 */
function useFollowBottom(turnCount: number) {
  const pinned = useRef(true)
  useEffect(() => {
    const track = () => {
      const { scrollHeight } = document.documentElement
      pinned.current = window.innerHeight + window.scrollY >= scrollHeight - 160
    }
    window.addEventListener('scroll', track, { passive: true })
    return () => window.removeEventListener('scroll', track)
  }, [])
  useEffect(() => {
    if (turnCount === 0) return
    pinned.current = true
    window.scrollTo({ top: document.documentElement.scrollHeight })
  }, [turnCount])
  // 不写依赖：生成进度、结果、展开的表都会改变高度，每次渲染后都要看一眼。
  useEffect(() => {
    if (turnCount > 0 && pinned.current) window.scrollTo({ top: document.documentElement.scrollHeight })
  })
}
