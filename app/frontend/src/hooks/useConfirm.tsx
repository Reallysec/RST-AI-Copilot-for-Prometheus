// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useState, type ReactNode } from 'react'

import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { useT } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'

type Opts = { destructive?: boolean; action?: string }
type Pending = { open: boolean; message: string; destructive: boolean; action?: string; resolve: (ok: boolean) => void }

/*
 * 替代 window.confirm：`const [confirm, confirmDialog] = useConfirm()`，
 * 组件里渲染 `{confirmDialog}`，调用处 `if (!(await confirm(msg, { destructive: true, action: t('delete') }))) return`。
 * `action` 是确认按钮上的动作词（「删除」「卸载」），不给就显示「确定」。
 * 关闭时只翻 open、保留 message，退场动画期间文字不会先消失。
 */
export function useConfirm(): [(message: string, opts?: Opts) => Promise<boolean>, ReactNode] {
  const c = useT(commonCopy)
  const [p, setP] = useState<Pending | null>(null)

  const confirm = useCallback(
    (message: string, opts?: Opts) =>
      new Promise<boolean>((resolve) =>
        setP({ open: true, message, destructive: opts?.destructive ?? false, action: opts?.action, resolve })),
    [],
  )
  const settle = (ok: boolean) => {
    if (!p?.open) return
    p.resolve(ok)
    setP({ ...p, open: false })
  }

  const dialog = (
    <AlertDialog open={p?.open ?? false} onOpenChange={(open) => { if (!open) settle(false) }}>
      <AlertDialogContent data-testid="confirm-dialog">
        <AlertDialogHeader>
          <AlertDialogTitle>{c('confirmTitle')}</AlertDialogTitle>
          <AlertDialogDescription className="whitespace-pre-line">{p?.message}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{c('cancel')}</AlertDialogCancel>
          <AlertDialogAction variant={p?.destructive ? 'destructive' : 'default'} onClick={() => settle(true)}>
            {p?.action ?? c('confirm')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
  return [confirm, dialog]
}
