// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Markdown } from '@/components/markdown'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useT } from '@/lib/i18n'
import { TERMS_MARKDOWN } from '@/lib/licenseTerms'
import { licenseCopy } from '@/locales/license'

// 打开时焦点给正文，可以直接用方向键滚动。
const focusBody = () => document.querySelector<HTMLElement>('[data-terms-body]')

/** 企业版商业许可协议，只读。协议只有英文一个版本，中文界面下也显示英文原文。 */
export function TermsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const t = useT(licenseCopy)
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl" initialFocus={focusBody}>
        <DialogHeader>
          <DialogTitle>{t('termsTitle')}</DialogTitle>
        </DialogHeader>
        <div
          className="max-h-[55vh] overflow-y-auto rounded-lg border border-border bg-background p-4"
          tabIndex={0}
          data-terms-body
          lang="en"
        >
          <Markdown>{TERMS_MARKDOWN}</Markdown>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{t('termsClose')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
