// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { SquareLock02Icon } from '@hugeicons/core-free-icons'

import { useEntitlements } from '@/lib/entitlements'
import { useT } from '@/lib/i18n'
import { shellCopy } from '@/locales/shell'

import type { NavItem } from './data'

/* 侧栏 / 标签上的小锁：这一页属于许可不含的企业版功能。点进去仍然能进 —— 看到的是预览。
   收起的侧栏上不画（图标列里多一把锁读起来像第二个图标）。 */
export function NavLock({ item }: { item: NavItem }) {
  const t = useT(shellCopy)
  const { can } = useEntitlements()
  if (!item.feature || can(item.feature)) return null
  return (
    <HugeiconsIcon
      icon={SquareLock02Icon}
      strokeWidth={2}
      aria-label={t('navLocked')}
      className="ms-auto size-3.5! shrink-0 text-muted-foreground in-data-[state=collapsed]:hidden"
    />
  )
}
