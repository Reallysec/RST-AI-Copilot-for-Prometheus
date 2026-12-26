// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode, RefObject } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowUp01Icon } from '@hugeicons/core-free-icons'

import { Frame, FrameHeader, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { useT } from '@/lib/i18n'
import { componentsCopy } from '@/locales/components'

/*
 * 提问框。上面一条放提问的前提（深度思考），下面是输入区。回答还在生成时也能
 * 接着打字，只是右下角的发送换成停止。输入框里的字由 ChatPanel 保管：空态和
 * 对话里的提问框不是同一个元素，换位置时字不能丢，换会话时要能一起清掉。
 */
export function AskBox({ busy, placeholder, note, tools, text, inputRef, onTextChange, onAsk, onStop }: {
  busy: boolean
  placeholder?: string
  note?: ReactNode
  tools?: ReactNode
  text: string
  inputRef: RefObject<HTMLTextAreaElement | null>
  onTextChange: (text: string) => void
  onAsk: (question: string) => void
  onStop: () => void
}) {
  const t = useT(componentsCopy)
  const question = text.trim()

  const ask = () => {
    if (!question) return
    onAsk(question)
    onTextChange('')
    inputRef.current?.focus()
  }

  return (
    <div className="mx-auto w-full max-w-6xl">
      {/* 有前提条时输入区上角是方的，和前提条接成一块。 */}
      <Frame dense spacing="sm" className="w-full dark:border-white/15">
        {tools && <FrameHeader className="flex-row flex-wrap items-center gap-1 bg-muted/50 py-1.5">{tools}</FrameHeader>}
        <FramePanel className={tools ? 'rounded-t-none p-0' : 'p-0'}>
          {/* 还没写字（发送键是禁用的）时整块变淡，写了字才亮起来。 */}
          <form
            className="flex flex-col rounded-lg has-disabled:bg-input/50 has-disabled:opacity-50 dark:bg-input/30"
            onSubmit={(e) => {
              e.preventDefault()
              ask()
            }}
          >
            <label htmlFor="copilot-composer" className="sr-only">{t('askCopilot')}</label>
            <textarea
              id="copilot-composer"
              ref={inputRef}
              value={text}
              placeholder={placeholder ?? t('askCopilot')}
              onChange={(e) => onTextChange(e.target.value)}
              onKeyDown={(e) => {
                // 输入法选词也会触发回车，那一下不能把话发出去；Shift+Enter 换行。
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  ask()
                }
              }}
              className="field-sizing-content max-h-48 min-h-16 w-full resize-none bg-transparent px-2.5 py-2 text-base outline-none placeholder:text-muted-foreground md:text-sm"
            />
            <div className="flex items-center justify-end px-2.5 pt-1.5 pb-2">
              {busy ? (
                <Button type="button" variant="outline" size="icon-sm" className="size-8" aria-label={t('stopGenerating')} title={t('stopGenerating')} onClick={onStop}>
                  <span aria-hidden="true" className="size-2.5 rounded-xs bg-foreground" />
                </Button>
              ) : (
                <Button type="submit" size="icon-sm" className="size-8" disabled={!question} aria-label={t('send')} title={`${t('send')} (Enter)`}>
                  <HugeiconsIcon icon={ArrowUp01Icon} strokeWidth={2} aria-hidden="true" />
                </Button>
              )}
            </div>
          </form>
        </FramePanel>
      </Frame>
      {note && <p className="mt-2 text-center text-xs text-muted-foreground">{note}</p>}
    </div>
  )
}
