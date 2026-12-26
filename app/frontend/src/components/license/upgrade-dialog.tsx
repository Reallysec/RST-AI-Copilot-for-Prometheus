// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { Clock01Icon, Key01Icon, LinkSquare01Icon, SquareLock02Icon } from '@hugeicons/core-free-icons'

import { ProductMark } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { IconTile } from '@/components/reui/icon-tile'
import { Item, ItemContent, ItemDescription, ItemTitle } from '@/components/ui/item'
import { Separator } from '@/components/ui/separator'
import { UPGRADE_NEEDED_EVENT, type UpgradeNeededDetail } from '@/lib/api'
import { useLang, useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { upgradeCopy, type UpgradeKey } from '@/locales/upgrade'

/*
 * 升级弹窗：顶上「本产品 → 锁」两个图标说明拦住的是什么，标题点名功能，下面两行
 * 写可以怎么办（导入许可 / 申请试用），底部取消和主操作。
 *
 * 全站只挂一个（AppShell 里的 <UpgradeHost/>），谁要弹就 openUpgrade(...)（lib/entitlements）；后端
 * 403 的兜底走同一个事件（lib/api.ts emitUpgradeNeeded），两条路弹出来是同一个框。
 */

/** 官网的试用页（/products/<slug>/trial 会跳到带产品参数的试用表单）。 */
const TRIAL_PATH = '/products/prometheus-ai-copilot/trial'

const TILE = '[--icon-tile-size:--spacing(9)] [--icon-tile-radius:var(--radius-lg)] [--icon-tile-icon-size:--spacing(4)]'
const EXTERNAL = { target: '_blank', rel: 'noopener noreferrer' } as const

interface Choice {
  icon: typeof Key01Icon
  title: string
  description: string
  /** 给了就整行是外链。 */
  href?: string
}

/** 「可以怎么办」的一行。 */
function Option({ icon, title, description, href }: Choice) {
  const link = href ? <a href={href} {...EXTERNAL} /> : undefined
  return (
    <Item render={link} className={cn('items-center flex-nowrap', link && 'hover:bg-muted/50')}>
      <IconTile className={TILE} variant="elevated">
        <HugeiconsIcon aria-hidden="true" icon={icon} strokeWidth={2} />
      </IconTile>
      <ItemContent className="gap-0.5 min-w-0">
        <ItemTitle>{title}</ItemTitle>
        <ItemDescription>{description}</ItemDescription>
      </ItemContent>
      {link ? <HugeiconsIcon aria-hidden="true" className="shrink-0 size-3.5 text-muted-foreground" icon={LinkSquare01Icon} strokeWidth={2} /> : null}
    </Item>
  )
}

/** 本产品 ··· 锁：纯装饰，读屏只念标题。 */
function LockedBadge() {
  const slot = 'flex size-9 items-center justify-center'
  return (
    <div aria-hidden="true" className="flex gap-2 items-center">
      <span className={slot}><ProductMark size={20} /></span>
      <span className="flex gap-1">
        <i className="size-1 rounded-full bg-muted-foreground/30" />
        <i className="size-1 rounded-full bg-muted-foreground/30" />
        <i className="size-1 rounded-full bg-muted-foreground/30" />
      </span>
      <span className={slot}><HugeiconsIcon className="size-4" icon={SquareLock02Icon} strokeWidth={2} /></span>
    </div>
  )
}

/** 监听升级事件，返回当前要讲的那一次（关掉时为 null）。 */
function useUpgradeRequest() {
  const [detail, setDetail] = useState<UpgradeNeededDetail | null>(null)
  useEffect(() => {
    const onNeed = (e: Event) => setDetail((e as CustomEvent<UpgradeNeededDetail>).detail)
    window.addEventListener(UPGRADE_NEEDED_EVENT, onNeed)
    return () => window.removeEventListener(UPGRADE_NEEDED_EVENT, onNeed)
  }, [])
  return [detail, () => setDetail(null)] as const
}

const CONTENT = cn(
  'flex flex-col min-h-0 overflow-hidden shadow-none',
  'max-h-[min(88vh,36rem)] max-w-[calc(100vw-1.5rem)] sm:max-w-sm',
  '**:data-[slot=dialog-close]:right-3 **:data-[slot=dialog-close]:top-3',
)

export function UpgradeHost() {
  const t = useT(upgradeCopy)
  const navigate = useNavigate()
  const prefix = useLang() === 'en' ? '/en' : ''
  // 打开时焦点落在主操作上；默认会落到第一个可聚焦元素，也就是试用外链，看上去像被选中了。
  const primary = useRef<HTMLButtonElement>(null)
  const [detail, close] = useUpgradeRequest()

  const target = detail?.feature ?? 'agentic_investigation'
  const title = t('needEnt', { feature: t(`fName_${target}` as UpgradeKey) })
  const description = t(`fDesc_${target}` as UpgradeKey)
  const choices: Choice[] = [
    { icon: Key01Icon, title: t('noteImport'), description: t('noteImportDesc') },
    // 试用这一行就是去官网申请的外链，和许可页的试用卡片、兄弟产品的升级弹窗一致。
    { icon: Clock01Icon, title: t('noteTrial'), description: t('noteTrialDesc'), href: `https://reallysec.com${prefix}${TRIAL_PATH}` },
  ]

  const goLicense = (hash?: string) => {
    close()
    void navigate({ to: '/license', hash })
  }

  return (
    <Dialog open={detail !== null} onOpenChange={(next) => { if (!next) close() }}>
      <DialogContent className={CONTENT} initialFocus={primary}>
        <div className="flex flex-col items-center shrink-0 gap-4 pt-4">
          <LockedBadge />
          <DialogHeader className="text-center items-center gap-1!">
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{description}</DialogDescription>
          </DialogHeader>
        </div>

        <div className="flex flex-col w-full gap-2">
          <Separator className="my-2" />
          {choices.map((c) => <Option key={c.title} {...c} />)}
        </div>

        <DialogFooter className="flex-col! items-stretch shrink-0 gap-2">
          <div className="grid grid-cols-2 w-full gap-2">
            <DialogClose render={<Button className="w-full" variant="outline" type="button" />}>{t('cancel')}</DialogClose>
            <Button ref={primary} className="w-full" type="button" onClick={() => goLicense()}>
              {t('importLicense')}
            </Button>
          </div>
          <Button className="self-center" size="sm" variant="link" type="button" onClick={() => goLicense('editions')}>
            {t('compare')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
