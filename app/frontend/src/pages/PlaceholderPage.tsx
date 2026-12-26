// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { PageHeader } from '@/components/shell/page-header'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { useT } from '@/lib/i18n'
import { shellCopy, type ShellKey } from '@/locales/shell'

/*
 * 占位页：导航结构先定下来，各移植流只需要把对应 route 文件里的 component
 * 换成自己的页面（routes/_app/<path>.tsx），不用碰导航和路由树。
 */
export function PlaceholderPage({ titleKey }: { titleKey: ShellKey }) {
  const t = useT(shellCopy)
  return (
    <div className="flex w-full flex-col gap-5">
      <PageHeader title={t(titleKey)} />
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyTitle>{t(titleKey)}</EmptyTitle>
          <EmptyDescription>{t('placeholderBody')}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    </div>
  )
}
