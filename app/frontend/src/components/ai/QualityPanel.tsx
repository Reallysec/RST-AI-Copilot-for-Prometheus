// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { HugeiconsIcon } from '@hugeicons/react'
import { Delete02Icon } from '@hugeicons/core-free-icons'

import { api, type ApiError, type CorrectionItem, type FailedCase } from '@/lib/api'
import { relativeTime, toMs } from '@/lib/history'
import { useT } from '@/lib/i18n'
import { aiSettingsCopy, type AiSettingsKey } from '@/locales/aiSettings'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { HintTip } from '@/components/hint-tip'
import { GatedButton } from '@/components/gated-button'
import { useIsAdmin } from '@/hooks/useGate'
import { useConfirm } from '@/hooks/useConfirm'
import { commonCopy } from '@/locales/common'

/*
 * 生成质量（管理员）—— 两张表：
 *  · 失败案例：👎 和「改口重问」记下来的问题，是评测集和提示词修订的来源；
 *  · 纠错样例：模型看过的每条纠正，留进知识库的、判为非持久事实丢掉的、重复的。
 */
const PAGE = 50

const OUTCOME_VARIANT = {
  captured: 'success-light',
  rejected: 'invert-light',
  duplicate: 'info-light',
  failed: 'destructive-light',
} as const

export function QualityPanel() {
  const t = useT(aiSettingsCopy)
  const cm = useT(commonCopy)
  const isAdmin = useIsAdmin()
  const [confirm, confirmDialog] = useConfirm()
  const [cases, setCases] = useState<{ total: number; cases: FailedCase[] } | null>(null)
  const [corr, setCorr] = useState<{ total: number; items: CorrectionItem[] } | null>(null)
  const [error, setError] = useState(false)

  const load = useCallback(() => {
    setError(false)
    void Promise.all([api.failedCases({ limit: PAGE }), api.corrections({ limit: PAGE })])
      .then(([c, k]) => { setCases(c); setCorr(k) })
      .catch(() => setError(true))
  }, [])
  useEffect(() => { if (isAdmin) load() }, [isAdmin, load])

  const remove = async (id: number) => {
    if (!(await confirm(t('qDeleteConfirm'), { destructive: true, action: cm('delete') }))) return
    try {
      await api.failedCaseDelete(id)
      toast.success(t('qDeleted'))
      load()
    } catch (e) {
      toast.error((e as ApiError).message || t('qLoadFailed'))
    }
  }

  if (!isAdmin) return <p className="text-sm text-muted-foreground">{t('actAdminOnly')}</p>
  if (error) return <p className="text-sm text-muted-foreground">{t('qLoadFailed')}</p>

  return (
    <div className="flex flex-col gap-5">
      {confirmDialog}
      <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
        <FrameHeader className="gap-1">
          <FrameTitle className="flex items-center gap-1.5">{t('qCasesTitle')}{cases ? ` · ${cases.total}` : ''}<HintTip text={t('qCasesDesc')} /></FrameTitle>
        </FrameHeader>
        <FramePanel className="bg-card px-5 py-2 shadow-none!">
          {cases && cases.cases.length === 0 && <p className="py-4 text-sm text-muted-foreground">{t('qCasesEmpty')}</p>}
          <ul className="divide-y">
            {cases?.cases.map((c) => (
              <li key={c.id} className="flex items-start gap-3 py-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="text-sm font-medium break-words">{c.question || '—'}</p>
                  {c.comment && <p className="text-sm text-muted-foreground break-words">{c.comment}</p>}
                  <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <Badge size="sm" variant="warning-light">
                      {t(c.signal === 'repeat_ask' ? 'qSignalRepeat' : c.correct ? 'qSignalCorrection' : 'qSignalDown')}
                    </Badge>
                    <span>{c.timestamp ? relativeTime(toMs(c.timestamp) ?? NaN) : ''}</span>
                    {c.prompt_version && <span>{t('qPromptVersion', { v: c.prompt_version })}</span>}
                  </p>
                </div>
                <GatedButton gate="admin" variant="ghost" size="icon-sm" aria-label={t('qDelete')} onClick={() => void remove(c.id)}>
                  <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} aria-hidden="true" />
                </GatedButton>
              </li>
            ))}
          </ul>
        </FramePanel>
      </Frame>

      <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
        <FrameHeader className="gap-1">
          <FrameTitle className="flex items-center gap-1.5">{t('qCorrTitle')}{corr ? ` · ${corr.total}` : ''}<HintTip text={t('qCorrDesc')} /></FrameTitle>
        </FrameHeader>
        <FramePanel className="bg-card px-5 py-2 shadow-none!">
          {corr && corr.items.length === 0 && <p className="py-4 text-sm text-muted-foreground">{t('qCorrEmpty')}</p>}
          <ul className="divide-y">
            {corr?.items.map((r) => (
              <li key={r.id} className="space-y-1 py-3">
                <p className="flex flex-wrap items-center gap-2">
                  <Badge size="sm" variant={OUTCOME_VARIANT[r.outcome] ?? 'invert-light'}>
                    {t(`qOutcome_${r.outcome}` as AiSettingsKey)}
                  </Badge>
                  <span className="text-xs text-muted-foreground">{relativeTime(toMs(r.ts) ?? NaN)}{r.owner ? ` · ${r.owner}` : ''}</span>
                </p>
                <p className="text-sm break-words">{r.correction}</p>
                {r.title && <p className="text-sm text-muted-foreground break-words">→ {r.title} — {r.content}</p>}
              </li>
            ))}
          </ul>
        </FramePanel>
      </Frame>
    </div>
  )
}
