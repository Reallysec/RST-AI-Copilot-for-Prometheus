// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useSidebar } from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { shellCopy } from '@/locales/shell'

/* 一段刻度：上段从底部转，下段从顶部转，悬停时两段折成一个指向收放方向的尖角。 */
const TICK = 'block h-2 w-0.5 bg-border transition-all duration-100 ease-linear group-hover/rail:bg-foreground/50'

/*
 * 贴在侧栏右边线上的收放把手（只在桌面，md 以下侧栏是抽屉）。竖向居中按顶栏
 * 下沿起算；刻度用边线本身的颜色，看起来是线上的一个节点，而不是把线戳断了。
 */
export function SidebarToggle() {
  const t = useT(shellCopy)
  const { state, toggleSidebar } = useSidebar()
  const open = state === 'expanded'
  // 展开时尖角朝左（收起），收起时朝右（展开）。
  const bend = open ? ['group-hover/rail:rotate-40', 'group-hover/rail:-rotate-40'] : ['group-hover/rail:-rotate-40', 'group-hover/rail:rotate-40']

  return (
    <button
      type="button"
      aria-label={open ? t('collapseNav') : t('expandNav')}
      onClick={toggleSidebar}
      style={{ left: open ? 'var(--sidebar-width)' : 'var(--sidebar-width-icon)' }}
      className="group/rail fixed top-[calc(var(--header-height)+50%)] z-30 hidden h-12 w-7 -translate-y-1/2 cursor-pointer items-center pl-2 outline-none transition-[left] duration-200 ease-linear focus-visible:rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 md:flex"
    >
      <span aria-hidden="true" className="flex flex-col items-center">
        <span className={cn(TICK, 'origin-bottom rounded-t-full', bend[0])} />
        <span className={cn(TICK, 'origin-top rounded-b-full', bend[1])} />
      </span>
      {/* 悬停时从把手右边滑出的小标签。 */}
      <span className="pointer-events-none absolute left-full -ml-2 -translate-x-0.5 rounded-md border border-border bg-foreground px-2 py-0.5 text-11 font-medium whitespace-nowrap text-background opacity-0 shadow-xs shadow-black/5 transition-all duration-200 ease-out group-hover/rail:translate-x-0 group-hover/rail:opacity-100">
        {open ? t('collapse') : t('expand')}
      </span>
    </button>
  )
}
