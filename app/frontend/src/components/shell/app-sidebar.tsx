// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Sidebar, SidebarContent, SidebarFooter, SidebarHeader } from '@/components/ui/sidebar'

import { NavHelp } from './nav-help'
import { NavMenu } from './nav-menu'
import { NavSearch } from './nav-search'

/*
 * 左侧导航。顶栏横贯全宽，侧栏从顶栏下沿开始，高度要减掉顶栏那一截；底色在
 * AppShell 上指到正文的底色，两列靠边线分开。
 *   上   命令面板入口 + 查询历史
 *   中   业务分组 + 管理分组
 *   下   文档 / 其他产品
 */
export function AppSidebar() {
  return (
    <Sidebar collapsible="icon" className="top-(--header-height) h-[calc(100svh-var(--header-height))]!">
      <SidebarHeader className="flex flex-row items-center px-2 in-data-[state=collapsed]:flex-col in-data-[state=collapsed]:items-start in-data-[state=collapsed]:justify-center">
        <div className="w-full flex-1 pt-2">
          <NavSearch />
        </div>
      </SidebarHeader>
      <SidebarContent className="gap-2 px-2">
        <NavMenu />
      </SidebarContent>
      <SidebarFooter className="px-2 pb-2">
        <NavHelp />
      </SidebarFooter>
    </Sidebar>
  )
}
