// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Add01Icon, RefreshIcon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { alertsApi, type Silence } from '@/lib/alertsApi'
import { useT, uiLocale } from '@/lib/i18n'
import { useConfirm } from '@/hooks/useConfirm'
import { silencesCopy, type SilencesKey } from '@/locales/silences'
import { PageHeader } from '@/components/shell/page-header'
import { SilenceDialog } from '@/components/alerts/SilenceDialog'
import { GatedButton } from '@/components/gated-button'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Frame, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/Pill'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

const STATES: Array<{ value: string; key: SilencesKey }> = [
  { value: 'active', key: 'stateActive' },
  { value: 'pending', key: 'statePending' },
  { value: 'expired', key: 'stateExpired' },
  { value: 'all', key: 'stateAll' },
]
const STATE_KEY: Record<string, SilencesKey> = { active: 'stateActive', pending: 'statePending', expired: 'stateExpired' }

function fmt(s: string) {
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString(uiLocale())
}

export function SilencesPage() {
  const t = useT(silencesCopy)
  const [state, setState] = useState('active')
  const [items, setItems] = useState<Silence[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [confirm, confirmDialog] = useConfirm()

  const load = useCallback(() => {
    setErr(null)
    alertsApi
      .silences(state === 'all' ? undefined : state)
      .then((r) => setItems(r.silences))
      .catch((e) => setErr(t('errLoad', { err: e instanceof Error ? e.message : String(e) })))
  }, [state, t])

  useEffect(() => load(), [load])

  async function expire(s: Silence) {
    if (!(await confirm(t('confirmExpire'), { destructive: true, action: t('expire') }))) return
    try {
      await alertsApi.expireSilence(s.id)
      toast.success(t('okExpired'))
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <GatedButton size="sm" onClick={() => setCreating(true)}>
            <HugeiconsIcon icon={Add01Icon} strokeWidth={2} className="size-3.5" />
            {t('newSilence')}
          </GatedButton>
        }
      />
      <div className="flex items-center gap-2">
        <Select value={state} onValueChange={(v) => setState(String(v ?? 'active'))}>
          <SelectTrigger className="h-8! w-36" aria-label={t('colState')}>
            <SelectValue>{(v) => t(STATES.find((s) => s.value === v)?.key ?? 'stateAll')}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {STATES.map((s) => <SelectItem key={s.value} value={s.value}>{t(s.key)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Button variant="outline" size="sm" onClick={load}>
          <HugeiconsIcon icon={RefreshIcon} strokeWidth={2} className="size-3.5" />
          {t('refresh')}
        </Button>
      </div>
      {err && <BlockError message={err} />}
      {items === null && !err ? (
        <BlockLoading className="py-12" />
      ) : items && (
        <Frame dense spacing="sm">
          <FramePanel className="p-0! shadow-none!">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('colMatchers')}</TableHead>
                  <TableHead>{t('colState')}</TableHead>
                  <TableHead>{t('colWindow')}</TableHead>
                  <TableHead>{t('colCreatedBy')}</TableHead>
                  <TableHead>{t('colComment')}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">{t('empty')}</TableCell>
                  </TableRow>
                ) : items.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell className="max-w-[360px]">
                      <div className="flex flex-wrap gap-1">
                        {s.matchers.map((m, i) => (
                          <code key={i} className="rounded bg-accent px-1.5 py-0.5 font-mono text-11">
                            {m.name}{m.isEqual === false ? '!' : ''}{m.isRegex ? '=~' : '='}{m.value}
                          </code>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell>
                      <Pill tone={s.status.state === 'active' ? 'blue' : 'gray'}>
                        {STATE_KEY[s.status.state] ? t(STATE_KEY[s.status.state]) : s.status.state}
                      </Pill>
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono text-11 text-muted-foreground">
                      {fmt(s.startsAt)} → {fmt(s.endsAt)}
                    </TableCell>
                    <TableCell className="text-13">{s.createdBy}</TableCell>
                    <TableCell className="max-w-[280px] truncate text-13" title={s.comment}>{s.comment}</TableCell>
                    <TableCell className="text-right">
                      {s.status.state !== 'expired' && (
                        <GatedButton variant="outline" size="sm" onClick={() => void expire(s)}>{t('expire')}</GatedButton>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </FramePanel>
        </Frame>
      )}
      {creating && <SilenceDialog open onOpenChange={setCreating} onCreated={load} />}
      {confirmDialog}
    </div>
  )
}
