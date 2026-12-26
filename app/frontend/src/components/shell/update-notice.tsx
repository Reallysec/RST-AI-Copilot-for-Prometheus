// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'

import { ReleaseNotes } from '@/components/settings/release-notes'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useIsAdmin } from '@/hooks/useGate'
import { api, type ReleaseNotice } from '@/lib/api'
import { useMe } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { releaseCopy } from '@/locales/release'

/*
 * 升级后给管理员看一次「已从 X 更新到 Y」。点「知道了」由服务器记下，所有管理员都
 * 不再显示；只是关掉窗口（Esc、点外面）的话，下次打开后台还会出现。
 */
export function UpdateNotice() {
  const t = useT(releaseCopy)
  // useIsAdmin 在账号信息回来之前先放行，这里要等到确定了再请求。
  const known = useMe() !== null
  const isAdmin = useIsAdmin() && known
  const [notice, setNotice] = useState<ReleaseNotice | null>(null)
  const gotIt = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!isAdmin) return
    let alive = true
    // 取不到就不提示：更新记录里还能看到。
    api.releaseNotice().then((r) => { if (alive) setNotice(r.notice) }, () => {})
    return () => { alive = false }
  }, [isAdmin])
  if (!notice) return null
  return (
    <Dialog open onOpenChange={(open) => !open && setNotice(null)}>
      <DialogContent showCloseButton={false} initialFocus={gotIt} className="sm:max-w-xl" data-testid="update-notice">
        <DialogHeader>
          <DialogTitle>{t('noticeTitle', { from: notice.version_from, to: notice.version_to })}</DialogTitle>
        </DialogHeader>
        <div className="max-h-[60dvh] overflow-y-auto" tabIndex={0} role="region" aria-label={t('whatsNew')}>
          <ReleaseNotes notes={notice.notes} before={false} />
        </div>
        <DialogFooter>
          <Button
            ref={gotIt}
            onClick={() => {
              setNotice(null)
              void api.releaseNoticeDismiss().catch(() => {})
            }}
          >
            {t('gotIt')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
