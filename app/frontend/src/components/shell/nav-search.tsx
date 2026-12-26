// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { Search01Icon } from '@hugeicons/core-free-icons'

import { HistoryButton } from '@/components/shell/history-button'
import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'
import { SidebarGroup, SidebarGroupContent } from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { modKeyCombo } from '@/lib/platformKey'
import { cn } from '@/lib/utils'
import { shellCopy } from '@/locales/shell'

/* 命令面板监听的就是这个快捷键；这里补发一次按键，打开它的路只有一条。 */
function openCommandPalette() {
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', metaKey: true }))
}

/*
 * 侧栏第一行：命令面板入口和查询历史，一个按名字找、一个按时间找。
 * 侧栏收起时两个按钮上下排，搜索框缩成和导航图标同一列的方块。
 */
export function NavSearch() {
  return (
    <SidebarGroup className="py-0">
      <SidebarGroupContent className={ROW}>
        <PaletteButton />
        <HistoryButton />
      </SidebarGroupContent>
    </SidebarGroup>
  )
}

/* 展开时横排；收起后竖排，32px 的窄栏并排放不下两个。 */
const ROW = cn('flex items-center gap-1', 'in-data-[state=collapsed]:flex-col')

/*
 * 放大镜中心距外沿 16px，和收起后的导航图标同一列；收起时只剩宽度在过渡，
 * overflow-hidden 防止那一下文字溢出窄栏。
 */
const PALETTE = cn(
  'h-8 min-w-0 flex-1 overflow-hidden justify-start gap-[5px] px-[7px] font-normal hover:bg-background',
  'transition-[width] duration-200 ease-linear',
  'in-data-[state=collapsed]:flex-none in-data-[state=collapsed]:w-8!',
)

function PaletteButton() {
  const t = useT(shellCopy)
  return (
    <Button
      variant="outline"
      className={PALETTE}
      onClick={openCommandPalette}
      aria-keyshortcuts="Meta+K Control+K"
      aria-haspopup="dialog"
      type="button"
    >
      <HugeiconsIcon aria-hidden="true" className="opacity-50 shrink-0 size-4" icon={Search01Icon} strokeWidth={2} />
      {/* 收起时字变透明而不是删掉：按钮的读屏名还要靠它。 */}
      <span className="truncate in-data-[state=collapsed]:text-transparent">{t('searchPlaceholder')}</span>
      <Kbd className="ms-auto in-data-[state=collapsed]:hidden">{modKeyCombo('K')}</Kbd>
    </Button>
  )
}
