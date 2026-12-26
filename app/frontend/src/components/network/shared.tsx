// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { Loading03Icon } from '@hugeicons/core-free-icons'

import { type IfaceStat, type Verdict } from '@/lib/networkApi'
import { useT } from '@/lib/i18n'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Pill } from '@/components/ui/Pill'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/* 网络四页共用的小件：判定徽标、加载中、TOP 表。格式化函数在 lib/networkFormat.ts。 */

const VERDICT: Record<Verdict, { key: NetworkKey; tone: 'gray' | 'sev-medium' | 'sev-high' | 'blue' }> = {
  ok: { key: 'covVerdictOk', tone: 'blue' },
  warn: { key: 'covVerdictWarn', tone: 'sev-medium' },
  fail: { key: 'covVerdictFail', tone: 'sev-high' },
  unknown: { key: 'covVerdictUnknown', tone: 'gray' },
}

export function VerdictPill({ verdict }: { verdict: Verdict }) {
  const t = useT(networkCopy)
  const v = VERDICT[verdict] ?? VERDICT.unknown
  return <Pill tone={v.tone}>{t(v.key)}</Pill>
}

export function Busy() {
  const t = useT(networkCopy)
  return (
    <div role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" aria-hidden="true" />
      {t('loading')}
    </div>
  )
}

/** 设备 / 接口 / 数值三列的 TOP 表；value 用 format 渲染。 */
export function IfaceTopTable({
  title,
  rows,
  format,
  error,
}: {
  title: string
  rows: IfaceStat[] | null
  format: (v: number) => string
  error?: string
}) {
  const t = useT(networkCopy)
  return (
    <Frame spacing="sm">
      <FrameHeader>
        <FrameTitle className="text-xs">{title}</FrameTitle>
      </FrameHeader>
      <FramePanel className="p-0">
        {error ? (
          <p className="p-3 text-sm text-destructive">{error}</p>
        ) : !rows || rows.length === 0 ? (
          <p className="p-3 text-sm text-muted-foreground">{t('posNoData')}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('colInstance')}</TableHead>
                <TableHead>{t('colInterface')}</TableHead>
                <TableHead className="text-right">{t('colValue')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r, i) => (
                <TableRow key={`${r.instance}-${r.ifName}-${r.direction ?? ''}-${i}`}>
                  <TableCell className="font-medium">{r.instance}</TableCell>
                  <TableCell className="max-w-56 truncate" title={r.ifAlias}>
                    {r.ifName}
                    {r.direction ? <span className="text-muted-foreground"> · {r.direction}</span> : null}
                    {r.ifAlias ? <span className="block truncate text-xs text-muted-foreground">{r.ifAlias}</span> : null}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{format(r.value)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </FramePanel>
    </Frame>
  )
}
