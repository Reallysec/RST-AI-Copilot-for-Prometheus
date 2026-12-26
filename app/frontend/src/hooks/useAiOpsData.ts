// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'

import { api } from '@/lib/api'
import { useIsAdmin } from '@/hooks/useGate'
import type { AuditSummary, Provider } from '@/components/ai/AiOpsOverview'

/** 过去 24 小时。和调用审计页的默认窗口一致。 */
function since24h(): string {
  return new Date(Date.now() - 24 * 3600_000).toISOString()
}

/**
 * 这一页三块（指标卡、故障转移链、调用活动）共用同一份数据；hook 拉一次，
 * 页面分发，免得三块各发一遍 /api/llm/providers。
 */
export function useAiOpsData() {
  // 调用量那一路来自 GET /api/audit/events，那条要管理员。非管理员拿到的是 403，
  // 而 403 被折进 `auditOff` 就成了「审计没开」——一句不真的话：审计开着，是这个
  // 账号读不到。所以这里根本不发那个请求，卡片直接说「仅管理员可见」。
  const isAdmin = useIsAdmin()
  const [providers, setProviders] = useState<Provider[] | null>(null)
  const [summary, setSummary] = useState<AuditSummary | null>(null)
  const [auditOff, setAuditOff] = useState(false)

  useEffect(() => {
    let alive = true
    void api.llmProviders()
      .then((r) => { if (alive) setProviders(r.providers as Provider[]) })
      .catch(() => { if (alive) setProviders([]) })
    // 审计可能整个是关的（系统设置里的开关）。取不到就不画调用那一路，
    // 而不是画成 0 —— 「没记」和「没有调用」是两个答案。
    if (isAdmin) {
      void api.auditEvents({ from_ts: since24h(), size: 1 })
        .then((r) => {
          if (!alive) return
          if (r.audit_enabled === false) setAuditOff(true)
          if (r.summary) setSummary(r.summary as AuditSummary)
        })
        .catch(() => { if (alive) setAuditOff(true) })
    }
    return () => { alive = false }
  }, [isAdmin])

  return { isAdmin, providers, summary, auditOff }
}
