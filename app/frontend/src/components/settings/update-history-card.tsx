// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon, ArrowUpRight01Icon } from '@hugeicons/core-free-icons'

import { Badge, type BadgeProps } from '@/components/reui/badge'
import { ReleaseNotes } from '@/components/settings/release-notes'
import { SettingsCard } from '@/components/settings/settings-card'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import type { ReleaseOverview, ReleaseRecord } from '@/lib/api'
import { uiLocale, useT } from '@/lib/i18n'
import { releaseCopy, type ReleaseKey } from '@/locales/release'

const RELEASES_URL = 'https://github.com/Reallysec/RST-AI-Copilot-for-Prometheus/releases'

const RESULT: Record<ReleaseRecord['state'], { key: ReleaseKey; variant: BadgeProps['variant'] }> = {
  succeeded: { key: 'resultOk', variant: 'success-light' },
  failed: { key: 'resultFailed', variant: 'destructive-light' },
  rolled_back: { key: 'resultRolledBack', variant: 'warning-light' },
}
const METHOD: Record<ReleaseRecord['method'], ReleaseKey> = {
  online: 'methodOnline', offline: 'methodOffline', cli: 'methodCli',
}

function when(iso: string): string {
  const d = new Date(iso)
  return iso && !Number.isNaN(d.getTime())
    ? d.toLocaleString(uiLocale(), { dateStyle: 'medium', timeStyle: 'short' })
    : '—'
}

/*
 * 最近三次更新，最近一次展开。没有记录时（新装，或刚升到带这个功能的版本）列当前
 * 和之前两个版本的说明：那不是更新记录，所以换个标题，也没有时间和结果。
 */
export function UpdateHistoryCard({ data }: { data: ReleaseOverview | null }) {
  const t = useT(releaseCopy)
  if (!data) return null
  const history = data.history
  return (
    <SettingsCard
      title={t(history.length > 0 ? 'historyTitle' : 'versionsTitle')}
      footer={
        <Button
          variant="outline"
          size="sm"
          className="self-start rounded-full"
          nativeButton={false}
          render={<a href={RELEASES_URL} target="_blank" rel="noopener noreferrer" />}
        >
          {t('allVersions')}
          <HugeiconsIcon icon={ArrowUpRight01Icon} strokeWidth={2} aria-hidden="true" className="size-3.5" />
        </Button>
      }
    >
      {history.length > 0 ? (
        history.map((r, i) => <RecordRow key={r.id} record={r} defaultOpen={i === 0} />)
      ) : (
        <div className="p-4"><ReleaseNotes notes={data.recent} before={false} /></div>
      )}
    </SettingsCard>
  )
}

function RecordRow({ record: r, defaultOpen }: { record: ReleaseRecord; defaultOpen: boolean }) {
  const t = useT(releaseCopy)
  const result = RESULT[r.state]
  const facts: Array<[ReleaseKey, string]> = [
    ['operator', r.operator || '—'],
    ['method', t(METHOD[r.method])],
  ]
  // 失败和回滚的，写明装完之后跑的到底是哪个版本。
  if (r.state !== 'succeeded') facts.push(['stillOn', r.version_now || '—'])
  if (r.rolled_back_at) facts.push(['rolledBackBy', r.rolled_back_by || '—'], ['rolledBackAt', when(r.rolled_back_at)])
  if (r.message) facts.push([r.state === 'succeeded' ? 'remark' : 'reason', r.message])
  return (
    <Collapsible defaultOpen={defaultOpen} className="not-last:border-b" data-testid="update-record">
      <CollapsibleTrigger className="flex w-full items-center gap-3 px-4 py-3 text-left">
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-mono text-sm">{r.version_from || '—'} → {r.version_to}</span>
          <time dateTime={r.finished_at} className="text-xs text-muted-foreground">{when(r.finished_at)}</time>
          <Badge size="sm" variant={result.variant}>{t(result.key)}</Badge>
        </span>
        <HugeiconsIcon
          icon={ArrowRight01Icon}
          strokeWidth={2}
          aria-hidden="true"
          className="size-4 shrink-0 text-muted-foreground transition-transform in-data-open:rotate-90"
        />
      </CollapsibleTrigger>
      <CollapsibleContent className="flex flex-col gap-4 px-4 pb-4">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-13">
          {facts.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{t(k)}</dt>
              <dd className="min-w-0 break-words">{v}</dd>
            </div>
          ))}
        </dl>
        {/* 往回走的更新没有「带来什么」可说。 */}
        {r.action === 'install' && (
          <div className="max-h-96 overflow-y-auto" tabIndex={0} role="region" aria-label={t('whatsNew')}>
            {/* 「升级前请注意」只在最新一条没升上去、还停在原版本时有用：再升级时还要照做。 */}
            <ReleaseNotes notes={r.notes} before={defaultOpen && r.version_now === r.version_from} />
          </div>
        )}
      </CollapsibleContent>
    </Collapsible>
  )
}
