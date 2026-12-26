// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Link, Outlet, useLocation } from '@tanstack/react-router'
import { useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon } from '@hugeicons/core-free-icons'

import { api } from '@/lib/api'
import { UpgradeHost } from '@/components/license/upgrade-dialog'
import { syncHistoryFromServer } from '@/lib/history'
import { useT } from '@/lib/i18n'
import { syncPrefsFromServer } from '@/lib/prefs'
import { cn } from '@/lib/utils'
import { CommandPalette } from '@/components/CommandPalette'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { HistoryDrawer } from '@/components/HistoryDrawer'
import { DatasourceSetupDialog } from '@/components/settings/DatasourceSetupDialog'
import { AppHeader } from '@/components/shell/app-header'
import { AppSidebar } from '@/components/shell/app-sidebar'
import { SidebarToggle } from '@/components/shell/sidebar-toggle'
import { UpdateNotice } from '@/components/shell/update-notice'
import { TopProgressBar } from '@/components/shell/top-progress-bar'
import { Button } from '@/components/ui/button'
import { SidebarInset, SidebarProvider } from '@/components/ui/sidebar'
import { Toaster } from '@/components/ui/sonner'
import { shellCopy } from '@/locales/shell'

/*
 * 应用外壳：顶栏横贯全宽，侧栏挂在它下面。
 *
 *   SidebarProvider(flex-col)
 *     └ AppHeader (sticky, --header-height 50px)
 *     └ div(flex)
 *         ├ AppSidebar (fixed, top-(--header-height)) + SidebarToggle
 *         └ SidebarInset —— 升级弹窗、横幅，然后是页面
 *
 * 导航栏是浅色的：`--sidebar` 取内容区底色，两列靠边线分开，选中行是 primary 混
 * 5% 的薄底。移动端的抽屉是 portal 出去的，浅色之后不用再给 body 抄一份 token。
 */

export function AppShell() {
  const { pathname } = useLocation()

  useEffect(() => {
    // Pull cross-device history + UI prefs from the server into the local cache.
    void syncHistoryFromServer()
    void syncPrefsFromServer()
  }, [])

  return (
    <SidebarProvider
      className={cn(
        'flex flex-col',
        // 浅色导航栏：底色就是内容区的底色，两列靠 sidebar 的 `border-r` 分开；
        // 选中行是 primary 混 5% 的一层薄底，不是另一套灰阶。
        '[--sidebar:var(--color-background)]',
        '[--sidebar-accent:color-mix(in_oklab,var(--color-primary)_5%,transparent)]',
        '[--sidebar-accent-foreground:var(--color-primary)]',
      )}
      style={{
        '--sidebar-width': '260px',
        '--sidebar-width-icon': '62px',
        '--header-height': '50px',
      } as CSSProperties}
    >
      {/* Outside the sidebar and the inset: the bar is fixed to the viewport
          and reports on the app, not on one column. */}
      <TopProgressBar />

      <AppHeader />

      <div className="flex min-w-0 flex-1">
        <AppSidebar />
        <SidebarToggle />

        {/* `min-w-0` 传进来而不是改 CLI 拥有的 `ui/sidebar.tsx`：flex 子项默认
            `min-width:auto`，宽表格会把内容列撑到比栏还宽，整页横滚。给回宽度
            控制权之后，表格在自己的滚动区里滚。 */}
        <SidebarInset className="min-w-0">
          <div className="flex min-w-0 flex-1 flex-col gap-4 p-4">
            <UpgradeHost />
            <DatasourceUnconfiguredBanner />
            {/* The boundary sits HERE, around the outlet, not around the router.
                A fallback replaces its children, so a boundary up there blanks
                the whole shell for the length of a chunk fetch.

                包在外面的 `Suspense` 拆了：路由器自己管每条路由的 chunk 等待（见
                router.tsx 里的 `defaultPendingComponent`，同样是 null：顶部进度条
                已经在报这段等待，空列中间闪 150ms 的 loader 只像卡顿）。 */}
            <ErrorBoundary resetKey={pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </SidebarInset>
      </div>

      <UpdateNotice />
      <HistoryDrawer />
      <CommandPalette />
      {/* Every signed-in screen passes through the shell, so the toaster lives here. */}
      <Toaster position="bottom-center" />
    </SidebarProvider>
  )
}

/*
 * 首次安装引导。Prometheus 连不上时，产品里几乎每个页面都会空着或报错，而原因只有一个
 * 且只有一个地方能改 —— 与其让客户挨个页面猜，不如在壳子上直接说这一句并给出
 * 入口。`/readyz` 免鉴权，所以刚装完、还没激活的机器也答得出来。
 *
 * 只探一次：这是「装完还没配」的一次性状态，不是需要盯着的运行指标；配完保存
 * 后设置页会自己刷新，横幅随下一次进页面消失。
 */
function DatasourceUnconfiguredBanner() {
  const t = useT(shellCopy)
  const loc = useLocation()
  const [notReady, setNotReady] = useState(false)
  /* 从没配过 = 新装的机器 → 直接弹配置框，那是使用前的必答题。
     配过但此刻不通 → 只挂横幅：客户在弹框里也修不好数据源，却会被挡住去激活页。 */
  const [setupOpen, setSetupOpen] = useState(false)
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    let alive = true
    void api
      .ready()
      .then((r) => {
        if (!alive) return
        setNotReady(!r.ready)
        setSetupOpen(!r.ready && !r.configured)
      })
      /* `/readyz` 这个请求本身失败 = 网关没起来，不是数据源连不上；下面那条横幅只讲
         后者，套上去会把人指去改数据源地址。这里只吞掉这个 rejection（不加 catch 会
         是一条未处理的 Promise 拒绝），什么都不显示。 */
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [])

  if (setupOpen && !dismissed) {
    return (
      <DatasourceSetupDialog
        open
        onClose={() => {
          setSetupOpen(false)
          setDismissed(true)
        }}
      />
    )
  }

  // 设置页上不显示 —— 人已经站在能修的地方了，再挂一条横幅只是占地方。
  if (!notReady || loc.pathname.startsWith('/settings')) return null
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3"
    >
      <span className="block size-1.5 shrink-0 rounded-full bg-warning" aria-hidden="true" />
      <p className="flex-1 text-13 leading-[1.6] text-warning-foreground">{t('promNotReady')}</p>
      <Button variant="outline" size="sm" render={<Link to="/settings" />}>
        {t('goConfigure')}
        <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3" />
      </Button>
    </div>
  )
}
