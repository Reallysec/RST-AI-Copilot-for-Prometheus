// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { Link } from '@tanstack/react-router'

import { Logo, ProductMark } from '@/components/Logo'
import { Badge } from '@/components/reui/badge'
import { Separator } from '@/components/ui/separator'
import { SidebarTrigger } from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { isSyncDegraded, SYNC_HEALTH_EVENT, syncWarning } from '@/lib/syncHealth'
import { shellCopy } from '@/locales/shell'

import { HeaderUser, LanguageToggle, ThemeToggle } from './header-controls'

/*
 * 横贯全宽的顶栏：左边是公司字标 | 产品标 + 产品名（回首页），右边是语言、明暗、
 * 头像，出了同步问题时前面多一枚徽标。当前在哪一页由侧栏高亮说明，这里不重复。
 *
 * 底边线画在 --header-height 以内：线画在外面顶栏就成了 51px，按变量算高度的页
 * 会多出 1px 的整页滚动条。
 */
export function AppHeader() {
  const t = useT(shellCopy)
  const product = t('productName')
  return (
    <header className="sticky top-0 z-50 flex h-(--header-height) w-full items-center border-b bg-background">
      <div className="flex h-full w-full items-center gap-2 px-4">
        <SidebarTrigger className="-ml-1 md:hidden" aria-label={t('menu')} />
        {/* 页面上只有这一处带这个读屏名，侧栏里不再放标志。 */}
        <Link
          to="/"
          aria-label={`RST · ${product}`}
          className="-mx-0.5 flex min-w-0 shrink items-center gap-2 rounded-md outline-none transition-opacity hover:opacity-90 focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Logo height={24} />
          <Separator orientation="vertical" className="mx-1 data-vertical:h-4 data-vertical:self-center" />
          <ProductMark size={20} className="shrink-0" />
          {/* 手机上顶栏还要放菜单键，只留产品标。 */}
          <span aria-hidden="true" className="hidden truncate text-13 leading-none font-medium tracking-tight text-foreground sm:inline">
            {product}
          </span>
        </Link>

        <div className="ml-auto flex shrink-0 items-center gap-1">
          <SyncWarning />
          <LanguageToggle />
          <ThemeToggle />
          <HeaderUser />
        </div>
      </div>
    </header>
  )
}

/* 离线同步出问题时才出现；放在顶栏而不是侧栏，侧栏收起时也看得见。 */
function SyncWarning() {
  const t = useT(shellCopy)
  const [degraded, setDegraded] = useState(isSyncDegraded)
  useEffect(() => {
    const update = () => setDegraded(isSyncDegraded())
    window.addEventListener(SYNC_HEALTH_EVENT, update)
    return () => window.removeEventListener(SYNC_HEALTH_EVENT, update)
  }, [])
  if (!degraded) return null
  return (
    <Badge variant="warning-light" className="hidden sm:inline-flex" title={syncWarning(t('syncScope'))}>
      <span aria-hidden="true" className="block size-1.5 rounded-full bg-current" />
      {t('notSynced')}
    </Badge>
  )
}
