// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 侧栏最底下两行：文档 / 其他产品，都开官网。
 * 账号块搬去了顶栏右上角，这个位置让给它们；运行版本号只在系统设置的在线更新里看。
 *
 * 官网 zh 是默认 locale、路径不带前缀，英文加 /en。
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { BookOpen01Icon, DashboardSquare02Icon } from '@hugeicons/core-free-icons'

import { useLang, useT } from '@/lib/i18n'
import { shellCopy, type ShellKey } from '@/locales/shell'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'

const SITE = 'https://reallysec.com'
const HELP_LINKS: Array<{ key: ShellKey; path: string; icon: typeof BookOpen01Icon }> = [
  { key: 'documentation', path: '/docs/prometheus-ai-copilot', icon: BookOpen01Icon },
  { key: 'otherProducts', path: '/products', icon: DashboardSquare02Icon },
]

export function NavHelp() {
  const t = useT(shellCopy)
  const prefix = useLang() === 'en' ? '/en' : ''
  return (
    <SidebarMenu>
      {HELP_LINKS.map((l) => (
        <SidebarMenuItem key={l.key}>
          <SidebarMenuButton
            size="sm"
            tooltip={t(l.key)}
            className="text-muted-foreground hover:text-foreground"
            render={<a href={`${SITE}${prefix}${l.path}`} target="_blank" rel="noreferrer" />}
          >
            <HugeiconsIcon icon={l.icon} strokeWidth={2} aria-hidden="true" />
            <span>{t(l.key)}</span>
          </SidebarMenuButton>
        </SidebarMenuItem>
      ))}
    </SidebarMenu>
  )
}
