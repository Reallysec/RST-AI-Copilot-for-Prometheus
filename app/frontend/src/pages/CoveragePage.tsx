// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Loading03Icon, RefreshCwIcon } from '@hugeicons/core-free-icons'

import { type ApiError } from '@/lib/api'
import { networkApi, type CoverageCheck } from '@/lib/networkApi'
import { useT, type Translate } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { Busy, VerdictPill } from '@/components/network/shared'
import { pct } from '@/lib/networkFormat'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/Pill'

/*
 * 监控覆盖基线（替代 E 的安全基线）：网到底有没有被看住。六项检查都在后端
 * （backend/network/coverage.py），这里按「缺口 → 注意 → 正常」排，每项给一句该怎么补。
 */

const ORDER = { fail: 0, warn: 1, unknown: 2, ok: 3 } as const
const SHOWN = 50

type Item = Record<string, unknown>
const s = (v: unknown) => (v == null ? '' : String(v))

function ItemLine({ check, item, t }: { check: CoverageCheck; item: Item; t: Translate<NetworkKey> }) {
  switch (check.id) {
    case 'not_collected':
      return (
        <>
          <span className="font-medium">{s(item.instance)}</span>
          <span className="text-muted-foreground"> · {[item.vendor, item.model, item.site, item.owner].filter(Boolean).map(s).join(' · ')}</span>
          <Pill tone={item.monitored ? 'sev-high' : 'gray'} className="ml-2">
            {t(item.monitored ? 'covMonitoredYes' : 'covMonitoredNo')}
          </Pill>
        </>
      )
    case 'snmp_failures': {
      const kind = s(item.kind) as 'down' | 'flaky' | 'slow'
      const label = t(`covKind_${kind}` as NetworkKey, {
        ratio: typeof item.fail_ratio === 'number' ? pct(item.fail_ratio, 0) : '',
        seconds: s(item.seconds),
      })
      return (
        <>
          <span className="font-medium">{s(item.instance)}</span>
          <Pill tone={kind === 'down' ? 'sev-high' : 'sev-medium'} className="ml-2">{label}</Pill>
        </>
      )
    }
    case 'missing_description':
      return (
        <>
          <span className="font-medium">{s(item.instance)}</span> {s(item.ifName)}
          <span className="text-muted-foreground"> · ifIndex {s(item.ifIndex)}</span>
        </>
      )
    case 'key_interface_rules':
      return (
        <>
          <span className="font-medium">{s(item.instance)}</span> {s(item.ifName)}
          {item.ifAlias ? <span className="text-muted-foreground"> · {s(item.ifAlias)}</span> : null}
          <Pill tone="sev-medium" className="ml-2">{t(`covCategory_${s(item.category)}` as NetworkKey)}</Pill>
        </>
      )
    case 'rule_quality':
      return (
        <>
          <span className="font-medium">{s(item.rule)}</span>
          {(item.problems as string[]).map((p) => (
            <Pill key={p} tone="sev-medium" className="ml-2">{t(`covProblem_${p}` as NetworkKey)}</Pill>
          ))}
        </>
      )
    default:
      return <span className="font-medium">{s(item.instance)}</span>
  }
}

function CheckCard({ check }: { check: CoverageCheck }) {
  const t = useT(networkCopy)
  const items = check.items.slice(0, SHOWN)
  return (
    <Frame spacing="sm">
      <FrameHeader className="flex flex-row items-center justify-between gap-2">
        <FrameTitle className="flex items-center gap-2 text-sm">
          {t(`covCheck_${check.id}` as NetworkKey)}
          <span className="tabular-nums text-muted-foreground">{check.count}</span>
        </FrameTitle>
        <VerdictPill verdict={check.verdict} />
      </FrameHeader>
      <FramePanel className="flex flex-col gap-2">
        {/* 这句是「怎么修」，检查通过时没有要修的，不显示。 */}
        {check.verdict !== 'ok' && (
          <p className="text-xs text-muted-foreground">{t(`covHint_${check.id}` as NetworkKey)}</p>
        )}
        {check.id === 'key_interface_rules' && check.rules_by_category && (
          <ul className="flex flex-col gap-0.5 text-xs">
            {Object.entries(check.rules_by_category).map(([cat, rules]) => (
              <li key={cat}>
                <span className="font-medium">{t(`covCategory_${cat}` as NetworkKey)}</span>
                {': '}
                {rules.length ? t('covRulesFound', { list: rules.join(', ') }) : t('covNoRules')}
                {/* 原来只挂一个光秃秃的数字，看不出数的是什么。 */}
                {check.missing_by_category ? ` · ${t('covUncoveredN', { n: check.missing_by_category[cat] ?? 0 })}` : ''}
              </li>
            ))}
          </ul>
        )}
        {check.count === 0 ? (
          <p className="text-sm text-muted-foreground">{t('covAllGood')}</p>
        ) : (
          <ul className="flex max-h-80 flex-col gap-1 overflow-y-auto text-sm">
            {items.map((item, i) => (
              <li key={i} className="flex flex-wrap items-center">
                <ItemLine check={check} item={item} t={t} />
              </li>
            ))}
          </ul>
        )}
        {check.count > items.length && (
          <p className="text-xs text-muted-foreground">{t('covMore', { shown: items.length, n: check.count })}</p>
        )}
      </FramePanel>
    </Frame>
  )
}

export function CoveragePage() {
  const t = useT(networkCopy)
  const [checks, setChecks] = useState<CoverageCheck[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const r = await networkApi.coverage()
      if (r.error) setError(r.error)
      setChecks([...r.checks].sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict]))
    } catch (e) {
      setError((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('covTitle')}
        actions={
          <Button onClick={() => void load()} disabled={loading}>
            <HugeiconsIcon icon={loading ? Loading03Icon : RefreshCwIcon} strokeWidth={2} className={cn('size-4', loading && 'animate-spin')} />
            {t('covRun')}
          </Button>
        }
      />
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {!checks && loading && <Busy />}
      {checks && (
        <div className="grid gap-3 @4xl:grid-cols-2">
          {checks.map((c) => <CheckCard key={c.id} check={c} />)}
        </div>
      )}
    </div>
  )
}
