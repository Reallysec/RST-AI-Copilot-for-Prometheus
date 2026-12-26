// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Markdown } from '@/components/markdown'
import type { ReleaseNote } from '@/lib/api'
import { useLang, useT } from '@/lib/i18n'
import { versionTexts } from '@/lib/releaseNotes'
import { cn } from '@/lib/utils'
import { releaseCopy } from '@/locales/release'

/** 各版本的「升级前请注意」合在一起；都没有就什么也不画。 */
export function BeforeUpgrade({ notes, className }: { notes: ReleaseNote[]; className?: string }) {
  const t = useT(releaseCopy)
  const items = versionTexts(notes, useLang()).filter((v) => v.before)
  if (items.length === 0) return null
  return (
    <section
      aria-label={t('before')}
      data-testid="release-before"
      className={cn('rounded-lg border border-warning/30 bg-warning/5 px-3 py-2.5', className)}
    >
      <h4 className="text-sm font-medium">{t('before')}</h4>
      {items.map((v) => (
        <div key={v.version}>
          {items.length > 1 && <p className="mt-2 font-mono text-xs text-muted-foreground">{v.version}</p>}
          <Markdown className="text-13">{v.before}</Markdown>
        </div>
      ))}
    </section>
  )
}

/**
 * 每个版本一段，新的在前；「升级前请注意」合并在最上面。取不到时明说，不留空白。
 * 更新后提示和更新记录里已经升级完了，传 `before={false}` 不再显示「升级前请注意」；
 * 这时只有这一段的版本也不显示，免得只剩一个空标题；全都只有这一段时什么也不画
 * （说明是取到了的，不能说没取到）。
 */
export function ReleaseNotes({ notes, before = true }: { notes: ReleaseNote[]; before?: boolean }) {
  const t = useT(releaseCopy)
  const all = versionTexts(notes, useLang())
  const versions = all.filter((v) => before || v.rest)
  if (versions.length === 0 && all.length > 0) return null
  if (versions.length === 0) return <p className="text-sm text-muted-foreground">{t('noNotes')}</p>
  return (
    <div className="flex min-w-0 flex-col gap-4 break-words" data-testid="release-notes">
      {before && <BeforeUpgrade notes={notes} />}
      {versions.map((v) => (
        <section key={v.version} aria-label={v.version}>
          <h4 className="flex items-baseline gap-2 text-sm font-medium">
            <span className="font-mono">{v.version}</span>
            {v.date && <time dateTime={v.date} className="text-xs font-normal text-muted-foreground">{v.date}</time>}
          </h4>
          {v.rest && <Markdown className="text-13">{v.rest}</Markdown>}
        </section>
      ))}
    </div>
  )
}
