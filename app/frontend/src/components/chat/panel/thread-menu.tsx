// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ChevronDownIcon } from '@hugeicons/core-free-icons'

import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Spinner } from '@/components/ui/spinner'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'
import type { ThreadSummary } from './types'

/** 当前会话的名字，点开按「今天 / 更早」列出别的会话。 */
export function ThreadMenu({ title, threads, activeId, busy, activity, onOpen }: {
  title: string
  threads: ThreadSummary[]
  activeId: string | null
  /** 当前会话还在出答案：那一行写正在做什么。 */
  busy: boolean
  activity: string
  onOpen: (id: string) => void
}) {
  const t = useT(componentsCopy)
  const [open, setOpen] = useState(false)
  const sections = [
    { label: t('threadToday'), rows: threads.filter((x) => x.recency === 'today') },
    { label: t('threadEarlier'), rows: threads.filter((x) => x.recency === 'earlier') },
  ].filter((s) => s.rows.length > 0)

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger render={<Button variant="ghost" size="sm" className="-ms-1 min-w-0 shrink px-2 font-medium" />}>
        <span className="truncate">{title}</span>
        <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} className="opacity-60" aria-hidden="true" />
      </PopoverTrigger>
      <PopoverContent align="start" className="max-h-96 w-84 max-w-(--available-width) gap-3 overflow-y-auto p-2">
        {sections.length === 0 && <p className="py-6 text-center text-xs text-muted-foreground">{t('noThreads')}</p>}
        {sections.map((section) => (
          <section key={section.label}>
            <h3 className="px-2 pb-1 text-xs font-normal text-muted-foreground">{section.label}</h3>
            <ul>
              {section.rows.map((row) => {
                const current = row.id === activeId
                return (
                  <li key={row.id}>
                    <button
                      type="button"
                      aria-current={current || undefined}
                      onClick={() => {
                        setOpen(false)
                        onOpen(row.id)
                      }}
                      className={cn(
                        'block w-full rounded-md px-2 py-1.5 text-left outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring',
                        current && 'bg-accent',
                      )}
                    >
                      <span className="block truncate text-sm">{row.title}</span>
                      {current && busy ? (
                        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                          <Spinner className="size-3" />
                          <span className="truncate">{activity}</span>
                        </span>
                      ) : (
                        <span className="block text-xs text-muted-foreground tabular-nums">
                          {[row.updatedLabel, row.note].filter(Boolean).join(' · ')}
                        </span>
                      )}
                    </button>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </PopoverContent>
    </Popover>
  )
}
