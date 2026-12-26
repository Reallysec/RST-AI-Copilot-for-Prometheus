// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Link, useLocation } from '@tanstack/react-router'

import {
  SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
} from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { shellCopy } from '@/locales/shell'

import { NAV_GROUPS, NAV_SECONDARY, type NavGroup } from './data'
import { isNavActive } from './nav-active'
import { NavLock } from './nav-lock'

/* 侧栏的全部分组：业务分组在前，管理类在后，同一种行高和图标。 */
export function NavMenu() {
  return [...NAV_GROUPS, ...NAV_SECONDARY].map((group) => <NavSection key={group.id} group={group} />)
}

function NavSection({ group }: { group: NavGroup }) {
  const t = useT(shellCopy)
  const { pathname } = useLocation()
  return (
    <SidebarGroup>
      {/* 侧栏收起时不写组名：图标列上方只会剩两个被截断的字。 */}
      {group.label && <SidebarGroupLabel className="in-data-[state=collapsed]:hidden">{t(group.label)}</SidebarGroupLabel>}
      <SidebarGroupContent>
        <SidebarMenu>
          {group.items.map((item) => {
            const label = t(item.label)
            return (
              <SidebarMenuItem key={item.id}>
                <SidebarMenuButton
                  isActive={isNavActive(pathname, item)}
                  tooltip={label}
                  render={<Link to={item.href as never} />}
                >
                  {item.icon}
                  <span>{label}</span>
                  <NavLock item={item} />
                </SidebarMenuButton>
              </SidebarMenuItem>
            )
          })}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  )
}
