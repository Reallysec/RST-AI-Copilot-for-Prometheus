// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useId, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Add01Icon, Cancel01Icon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { alertsApi, type SilenceMatcher } from '@/lib/alertsApi'
import { useT, type Translate } from '@/lib/i18n'
import { silencesCopy, type SilencesKey } from '@/locales/silences'
import { GatedButton } from '@/components/gated-button'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

const DURATIONS = [1, 2, 4, 8, 24, 72, 168]

/**
 * 新建静默。两种来源：
 *  - `fingerprint`：从一条告警一键静默 —— 后端按它的全部标签生成匹配条件
 *  - `matchers`：预填的条件（分诊聚类、静默页手写），可编辑
 */
export function SilenceDialog({
  open, onOpenChange, fingerprint, alertName, matchers: initial, onCreated,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  fingerprint?: string
  alertName?: string
  matchers?: SilenceMatcher[]
  onCreated?: (id: string) => void
}) {
  const t = useT(silencesCopy)
  const [matchers, setMatchers] = useState<SilenceMatcher[]>(initial ?? [{ name: '', value: '' }])
  const [hours, setHours] = useState(2)
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const commentId = useId()
  const errId = useId()

  const patch = (i: number, p: Partial<SilenceMatcher>) =>
    setMatchers((cur) => cur.map((m, j) => (j === i ? { ...m, ...p } : m)))

  async function submit() {
    const clean = matchers.filter((m) => m.name.trim())
    if (!comment.trim()) return setErr(t('dlgNeedComment'))
    if (!fingerprint && clean.length === 0) return setErr(t('dlgNeedMatcher'))
    setBusy(true)
    setErr(null)
    try {
      const r = await alertsApi.createSilence(
        fingerprint
          ? { fingerprint, duration_hours: hours, comment: comment.trim() }
          : { matchers: clean, duration_hours: hours, comment: comment.trim() },
      )
      toast.success(t('okCreated', { id: r.silenceID.slice(0, 8) }))
      onCreated?.(r.silenceID)
      onOpenChange(false)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{t('dlgTitle')}</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          {fingerprint ? (
            <p className="rounded-md bg-accent px-3 py-2 text-13">{t('dlgFromAlert', { name: alertName ?? fingerprint })}</p>
          ) : (
            <div className="flex flex-col gap-2">
              <Label className="text-xs text-muted-foreground">{t('dlgMatchers')}</Label>
              {matchers.map((m, i) => (
                <div key={i} className="flex items-center gap-2">
                  <Input aria-label={t('dlgMatcherName')} placeholder={t('dlgMatcherName')} value={m.name}
                    onChange={(e) => patch(i, { name: e.target.value })} className="h-8 w-36 font-mono text-12" />
                  <span className="font-mono text-12 text-muted-foreground">{m.isRegex ? '=~' : '='}</span>
                  <Input aria-label={t('dlgMatcherValue')} placeholder={t('dlgMatcherValue')} value={m.value}
                    onChange={(e) => patch(i, { value: e.target.value })} className="h-8 flex-1 font-mono text-12" />
                  <Label className="flex items-center gap-1 text-11 font-normal text-muted-foreground">
                    <Checkbox checked={!!m.isRegex} onCheckedChange={(v) => patch(i, { isRegex: !!v })} />
                    {t('dlgRegex')}
                  </Label>
                  <Button variant="ghost" size="icon-sm" aria-label={t('dlgRemoveMatcher')}
                    onClick={() => setMatchers((cur) => cur.filter((_, j) => j !== i))}>
                    <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" />
                  </Button>
                </div>
              ))}
              <Button variant="outline" size="sm" className="self-start"
                onClick={() => setMatchers((cur) => [...cur, { name: '', value: '' }])}>
                <HugeiconsIcon icon={Add01Icon} strokeWidth={2} className="size-3.5" />
                {t('dlgAddMatcher')}
              </Button>
            </div>
          )}
          <div className="flex flex-col gap-2">
            <Label className="text-xs text-muted-foreground">{t('dlgDuration')}</Label>
            <Select value={String(hours)} onValueChange={(v) => setHours(Number(v ?? 2))}>
              <SelectTrigger className="w-40" aria-label={t('dlgDuration')}>
                <SelectValue>{(v) => fmtHours(Number(v), t)}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {DURATIONS.map((h) => <SelectItem key={h} value={String(h)}>{fmtHours(h, t)}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-2">
            {/* 标签原来没连到输入框：备注是必填项，读屏只念出占位符。 */}
            <Label htmlFor={commentId} className="text-xs text-muted-foreground">{t('dlgComment')}</Label>
            <Textarea id={commentId} value={comment} onChange={(e) => setComment(e.target.value)}
              aria-required="true" aria-invalid={err === t('dlgNeedComment') || undefined}
              aria-describedby={err ? errId : undefined}
              placeholder={t('dlgCommentPlaceholder')} className="min-h-[72px] text-13" />
          </div>
          {err && <p id={errId} role="alert" className="text-12 text-destructive">{err}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{t('dlgCancel')}</Button>
          <GatedButton onClick={() => void submit()} disabled={busy}>{t('dlgSubmit')}</GatedButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function fmtHours(h: number, t: Translate<SilencesKey>): string {
  return h >= 24 && h % 24 === 0 ? t('days', { n: h / 24 }) : t('hours', { n: h })
}
