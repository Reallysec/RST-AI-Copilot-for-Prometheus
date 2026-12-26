// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { Activity02Icon, AiBrain01Icon, Analytics01Icon, BellRingIcon, BookOpen02Icon, ChartIncreaseIcon, CheckListIcon, DashboardSquare01Icon, FileValidationIcon, LicenseIcon, NotificationOff01Icon, ScrollTextIcon, Search02Icon, Sent02Icon, Settings01Icon, ServerStack01Icon, Table01Icon, TaskDone02Icon, UserGroupIcon, WorkHistoryIcon } from '@hugeicons/core-free-icons'
import type { ReactNode } from 'react'

import type { PaidFeature } from '@/lib/api'
import type { ShellKey } from '@/locales/shell'

/*
 * Icons are picked by measured extent, not by name. hugeicons draws each glyph
 * to its own bounds inside the 24 box, and the `size-4` the rail applies scales
 * the box, not the art — so a glyph drawn 10 units tall (`TrendingUpIcon`) sits
 * beside one drawn 21 units tall (`CheckListIcon`) and the rail reads as
 * two icon sizes. Everything here measures 19–21 on both axes. Before swapping
 * one in, measure it the same way rather than trusting that two names from the
 * same set are drawn alike.
 *
 * Extent is not the whole story: stroke density counts too. Baseline used to
 * carry `ClipboardCheckIcon`, which measures in range but stacks a frame, a
 * clip and a tick inside 18px — at rail size it reads a weight heavier than
 * every icon beside it, even though all 18 are drawn at `strokeWidth={2}`.
 * `CheckListIcon` is the same height with one layer fewer.
 *
 * Navigation data: flat items carrying their own icon element, grouped, plus a secondary set
 * pinned to the bottom of the rail.
 *
 * The shape allows any number of groups. The secondary set holds the
 * administrative destination: something an operator visits occasionally, not
 * the one they work in.
 *
 * 侧栏原来有 16 条，一屏装不下也读不完。现在**两层**：侧栏只放「一天要开几次」
 * 的入口，同一件事的其它面搬进页面顶部的横向标签（见 NAV_TABS 与 page-tabs.tsx，
 * 版式照「投递与通知」页里那三个页签）。路由一条没动，每个标签仍是自己的 URL ——
 * 深链、命令面板、e2e 都不用跟着改。
 */

export type NavItem = {
  id: string
  /** 文案键，不是文案本身。渲染的地方 t(item.label) —— 导航是全站唯一一处
      「同一个名字在四个组件里出现」的地方，存成中文就得翻四遍。 */
  label: ShellKey
  href: string
  icon: ReactNode
  /** Exact match only. Used for "/" so every route does not light it up. */
  exact?: boolean
  /** 整页属于企业版功能：许可不含时侧栏 / 标签上挂一把锁，进去是预览。 */
  feature?: PaidFeature
}

export type NavGroup = { id: string; label?: ShellKey; items: NavItem[] }

/*
 * 结构（2026-10-05 移植定稿）：
 *   侧栏主区四组 —— 运营 / 告警 / 网络 / 参考，每天要开的页都在这里。
 *   侧栏底部两组 —— 管理、审计·通知，各露出族长一条，其余是页顶标签（NAV_TABS）。
 * 新页面先挂占位路由（routes/_app/<path>.tsx → PlaceholderPage），各流只填页面内容。
 * 新加的六个图标没有逐个量过外框（见上面关于 extent 的说明），平台流统一过一遍。
 */

/* 既进侧栏又是标签族的族长，两处引用同一个对象 —— 名字和图标只写一次。 */
const USERS: NavItem = { id: 'users', label: 'navUsers', href: '/users', icon: <HugeiconsIcon icon={UserGroupIcon} strokeWidth={2} aria-hidden="true" /> }
const AUDIT: NavItem = { id: 'audit', label: 'navAudit', href: '/audit', icon: <HugeiconsIcon icon={ScrollTextIcon} strokeWidth={2} aria-hidden="true" /> }

export const NAV_GROUPS: NavGroup[] = [
  {
    // 值班动线：问 → 回看 → 批量清 → 固化成规则。
    id: 'ops',
    label: 'groupOps',
    items: [
      { id: 'chat', label: 'navChat', href: '/', icon: <HugeiconsIcon icon={Search02Icon} strokeWidth={2} aria-hidden="true" />, exact: true },
      { id: 'analysis', label: 'navAnalysis', href: '/analysis', icon: <HugeiconsIcon icon={WorkHistoryIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'triage', label: 'navTriage', href: '/triage', icon: <HugeiconsIcon icon={TaskDone02Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'alert-rules', label: 'navAlertRules', href: '/alert-rules', icon: <HugeiconsIcon icon={FileValidationIcon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
  {
    id: 'alerts',
    label: 'groupAlerts',
    items: [
      { id: 'alerts', label: 'navAlerts', href: '/alerts', icon: <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'silences', label: 'navSilences', href: '/silences', icon: <HugeiconsIcon icon={NotificationOff01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'reports', label: 'navReports', href: '/reports', icon: <HugeiconsIcon icon={Analytics01Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
  {
    id: 'network',
    label: 'groupNetwork',
    items: [
      { id: 'posture', label: 'navPosture', href: '/posture', icon: <HugeiconsIcon icon={DashboardSquare01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'inventory', label: 'navInventory', href: '/inventory', icon: <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'coverage', label: 'navCoverage', href: '/coverage', icon: <HugeiconsIcon icon={CheckListIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'capacity', label: 'navCapacity', href: '/capacity', icon: <HugeiconsIcon icon={ChartIncreaseIcon} strokeWidth={2} aria-hidden="true" />, feature: 'capacity_forecast' },
    ],
  },
  {
    // 不是今天要处置的事，是处置时要查的依据。
    id: 'reference',
    label: 'groupReference',
    items: [
      { id: 'metric-dictionary', label: 'navMetricDict', href: '/metric-dictionary', icon: <HugeiconsIcon icon={Table01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'kb', label: 'navKb', href: '/knowledge-base', icon: <HugeiconsIcon icon={BookOpen02Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
]

/* 侧栏底部：装完不常动的两族，各露族长一条。 */
export const NAV_SECONDARY: NavGroup[] = [
  { id: 'admin', label: 'groupAdmin', items: [USERS] },
  { id: 'audit-notify', label: 'groupAuditNotify', items: [AUDIT] },
]

/*
 * 页面顶部的横向标签族。族里第一条是族长（侧栏上露出来的那条），点进去之后整族
 * 都在顶上排开。分族的依据是「同一件事的不同面」。
 */
export const NAV_TABS: NavGroup[] = [
  {
    id: 'admin',
    items: [
      USERS,
      { id: 'ai', label: 'navAi', href: '/ai-settings', icon: <HugeiconsIcon icon={AiBrain01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'license', label: 'navLicense', href: '/license', icon: <HugeiconsIcon icon={LicenseIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'settings', label: 'navSettings', href: '/settings', icon: <HugeiconsIcon icon={Settings01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'platform', label: 'navPlatform', href: '/platform', icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
  {
    id: 'audit-notify',
    items: [
      AUDIT,
      { id: 'notify', label: 'navNotify', href: '/notify', icon: <HugeiconsIcon icon={Sent02Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
]

/*
 * Every destination the shell knows about —— 命令面板和面包屑都读这份。
 * 标签族里的目的地也要在册：它们不在侧栏上，⌘K 就是找到它们最快的路。
 * 族长同时出现在两处，按 href 去重。
 */
export const ALL_NAV: NavItem[] = [
  ...NAV_GROUPS.flatMap((g) => g.items),
  ...NAV_SECONDARY.flatMap((g) => g.items),
  ...NAV_TABS.flatMap((g) => g.items),
].filter((item, i, all) => all.findIndex((o) => o.href === item.href) === i)
