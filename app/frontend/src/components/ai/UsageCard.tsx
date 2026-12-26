// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'

import { api, type LlmUsageSummary } from '@/lib/api'
import { useIsAdmin } from '@/hooks/useGate'
import { useT, uiLocale } from '@/lib/i18n'
import { aiSettingsCopy } from '@/locales/aiSettings'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/*
 * 调用量 —— 近 30 天按供应商 / 模型累计的调用次数和 token 数（GET /api/llm/usage）。
 * 只画 token，不换算成钱：各家单价不同、还会变，写死一张价目表迟早和账单对不上。
 */
export function UsageCard() {
  const t = useT(aiSettingsCopy)
  // 管理员才读得到；非管理员直接说「仅管理员可见」，不把 403 画成「没有调用」。
  const isAdmin = useIsAdmin()
  const [data, setData] = useState<LlmUsageSummary | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!isAdmin) return
    let alive = true
    void api.llmUsage(30)
      .then((r) => { if (alive) setData(r) })
      .catch(() => { if (alive) setFailed(true) })
    return () => { alive = false }
  }, [isAdmin])

  const rows = data?.by_model ?? []
  const fmt = (n: number) => n.toLocaleString(uiLocale())
  const empty = !isAdmin ? t('actAdminOnly') : failed ? t('usageLoadFailed') : data && rows.length === 0 ? t('usageEmpty') : null

  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
      <FrameHeader className="gap-1">
        <FrameTitle>{t('usageTitle')}</FrameTitle>
      </FrameHeader>
      <FramePanel className="bg-card px-0 py-1 shadow-none!">
        {empty ? (
          <p className="px-5 py-6 text-sm text-muted-foreground">{empty}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="ps-5">{t('usageModel')}</TableHead>
                <TableHead className="text-end">{t('usageCalls')}</TableHead>
                <TableHead className="text-end">{t('usagePrompt')}</TableHead>
                <TableHead className="pe-5 text-end">{t('usageCompletion')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={`${r.provider}/${r.model}`}>
                  <TableCell className="ps-5">
                    <span className="font-medium">{r.provider}</span>
                    <span className="ms-2 text-muted-foreground">{r.model}</span>
                  </TableCell>
                  <TableCell className="text-end tabular-nums">{fmt(r.calls)}</TableCell>
                  <TableCell className="text-end tabular-nums">{fmt(r.prompt_tokens)}</TableCell>
                  <TableCell className="pe-5 text-end tabular-nums">{fmt(r.completion_tokens)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </FramePanel>
    </Frame>
  )
}
