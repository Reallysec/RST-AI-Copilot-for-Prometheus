// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 指标字典 — the content pack's metric dictionary (replaces the ES field
 * dictionary). Browse / search by vendor and MIB; the live column says whether
 * the metric has series in Prometheus right now. Each common query can be sent
 * to the query page as a question.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { ChevronDownIcon, ChevronRightIcon, RefreshCwIcon, Search01Icon } from '@hugeicons/core-free-icons'
import { PageHeader } from '@/components/shell/page-header'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { type ApiError } from '@/lib/api'
import { setPending } from '@/lib/history'
import { getLang, useT } from '@/lib/i18n'
import { promApi, type MetricDictEntry, type MetricDictResponse } from '@/lib/promql'
import { cn } from '@/lib/utils'
import { metricDictCopy } from '@/locales/metricDict'
import { HintTip } from '@/components/hint-tip'

export function MetricDictionaryPage() {
  const t = useT(metricDictCopy)
  const navigate = useNavigate()
  const [data, setData] = useState<MetricDictResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [q, setQ] = useState('')
  const [vendor, setVendor] = useState('')
  const [file, setFile] = useState('')
  const [onlyData, setOnlyData] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const zh = getLang() === 'zh'

  const load = useCallback(async () => {
    setChecking(true)
    try {
      setData(await promApi.metricDictionary(true))
      setError(null)
    } catch (e) {
      setError((e as ApiError).message || t('errLoad'))
    } finally {
      setChecking(false)
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  const live = data?.live
  const rows = useMemo(() => {
    if (!data) return []
    const needle = q.trim().toLowerCase()
    return data.entries.filter((e) => {
      if (vendor && !e.vendors.includes(vendor)) return false
      if (file && e.file !== file) return false
      if (onlyData && !(live?.present[e.name] ?? 0)) return false
      if (!needle) return true
      return [e.name, e.description_zh, e.description_en, e.labels.join(' '), e.source]
        .some((s) => s.toLowerCase().includes(needle))
    })
  }, [data, q, vendor, file, onlyData, live])

  const ask = (question: string) => {
    setPending({ question })
    void navigate({ to: '/' })
  }

  const select = 'h-9 rounded-md bg-card px-2 text-sm outline-none [box-shadow:var(--shadow-ring-light)] focus:[box-shadow:var(--shadow-ring)]'

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <Button variant="outline" onClick={() => void load()} disabled={checking}>
            <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className={cn('size-4', checking && 'animate-spin')} />
            {t('refreshLive')}
          </Button>
        }
      />

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {live && !live.reachable && (
        <Alert>
          <AlertDescription>{t('liveUnreachable')}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-56 flex-1">
          <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('searchPlaceholder')}
            aria-label={t('searchPlaceholder')} className="ps-8" />
        </div>
        <select value={vendor} onChange={(e) => setVendor(e.target.value)} className={select} aria-label={t('colVendors')}>
          <option value="">{t('allVendors')}</option>
          {(data?.vendors ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {(zh ? v.name_zh : v.name_en) || v.id}
              {v.tier !== undefined ? ` · ${t('tier', { n: v.tier })}` : ''}
            </option>
          ))}
        </select>
        <select value={file} onChange={(e) => setFile(e.target.value)} className={select} aria-label={t('filterSource')}>
          <option value="">{t('allSources')}</option>
          {(data?.files ?? []).map((f) => (
            <option key={f.file} value={f.file}>
              {Array.isArray(f.source) ? f.source.join(', ') : String(f.source ?? f.file)}
            </option>
          ))}
        </select>
        <label className="inline-flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={onlyData} onChange={(e) => setOnlyData(e.target.checked)} disabled={!live?.reachable} />
          {t('onlyWithData')}
        </label>
        <span className="text-sm text-muted-foreground tabular-nums">{t('count', { n: rows.length })}</span>
      </div>

      {!data && !error && (
        <div className="space-y-2">
          {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-10 w-full" />)}
        </div>
      )}

      {data && (
        <Frame>
          <FramePanel className="overflow-x-auto p-0">
            <table className="w-full text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('colMetric')}</th>
                  <th className="px-3 py-2 font-medium">{t('colType')}</th>
                  <th className="hidden px-3 py-2 font-medium md:table-cell">{t('colVendors')}</th>
                  <th className="px-3 py-2 text-right font-medium">
                    {/* 页头那段说明删了：「生成 PromQL 用这份字典」是标语；唯一的隐含行为是这一列是实测，进问号。 */}
                    <span className="inline-flex items-center justify-end gap-1">{t('colLive')}<HintTip text={t('liveHint')} /></span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && (
                  <tr><td colSpan={4} className="px-3 py-6 text-center text-muted-foreground">{t('empty')}</td></tr>
                )}
                {rows.map((e) => (
                  <Row key={`${e.file}:${e.name}`} e={e} zh={zh} live={live}
                    open={open === `${e.file}:${e.name}`}
                    onToggle={() => setOpen((o) => (o === `${e.file}:${e.name}` ? null : `${e.file}:${e.name}`))}
                    onAsk={ask} />
                ))}
              </tbody>
            </table>
          </FramePanel>
        </Frame>
      )}

      {!!data?.recording_rules.length && (
        <section className="space-y-2">
          <h2 className="text-sm font-medium">{t('recordingRules')}</h2>
          <ul className="space-y-1">
            {data.recording_rules.map((r) => (
              <li key={r.name} className="flex flex-wrap items-baseline gap-2 text-12">
                <code className="font-mono text-foreground">{r.name}</code>
                <LiveBadge n={live?.present[r.name]} reachable={live?.reachable} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function Row({ e, zh, live, open, onToggle, onAsk }: {
  e: MetricDictEntry
  zh: boolean
  live: MetricDictResponse['live']
  open: boolean
  onToggle: () => void
  onAsk: (q: string) => void
}) {
  const t = useT(metricDictCopy)
  const desc = (zh ? e.description_zh : e.description_en || e.description_zh) || ''
  const notes = zh ? e.notes_zh : e.notes_en || e.notes_zh
  return (
    <>
      <tr className="border-t border-border/60 align-top">
        <td className="px-3 py-2">
          <button type="button" onClick={onToggle} aria-expanded={open} className="flex items-start gap-1.5 text-left">
            <HugeiconsIcon icon={open ? ChevronDownIcon : ChevronRightIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
            <span>
              <code className="font-mono text-13 font-medium text-foreground">{e.name}</code>
              {e.placeholder && <Badge size="sm" variant="warning-light" className="ms-2" title={t('placeholderTitle')}>{t('placeholder')}</Badge>}
              <span className="mt-0.5 block text-12 text-muted-foreground">{desc}</span>
            </span>
          </button>
        </td>
        <td className="px-3 py-2 font-mono text-12 text-muted-foreground">{e.type}{e.unit ? ` · ${e.unit}` : ''}</td>
        <td className="hidden px-3 py-2 text-12 text-muted-foreground md:table-cell">{e.vendors.join(', ')}</td>
        <td className="px-3 py-2 text-right"><LiveBadge n={live?.present[e.name]} reachable={live?.reachable} /></td>
      </tr>
      {open && (
        <tr className="bg-muted/30">
          <td colSpan={4} className="space-y-2 px-8 py-3 text-12">
            <p className="text-muted-foreground">{e.source} · <code>{e.file}</code></p>
            {e.labels.length > 0 && (
              <p><span className="text-muted-foreground">{t('labels')}：</span><code className="font-mono">{e.labels.join(', ')}</code></p>
            )}
            {e.enum && (
              <p>
                <span className="text-muted-foreground">{t('enumValues')}：</span>
                {Object.entries(e.enum).map(([k, v]) => `${k}=${v}`).join(' · ')}
              </p>
            )}
            {e.promql.length > 0 && (
              <div className="space-y-1">
                <p className="text-muted-foreground">{t('examples')}</p>
                {e.promql.map((p, i) => {
                  const d = (zh ? p.desc_zh : p.desc_en || p.desc_zh) || ''
                  return (
                    <div key={i} className="flex flex-wrap items-center gap-2">
                      <span>{d}</span>
                      <code className="rounded bg-card px-1.5 py-0.5 font-mono">{p.expr}</code>
                      {d && (
                        <button type="button" onClick={() => onAsk(d)} className="text-info underline-offset-2 hover:underline">
                          {t('askThis')}
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
            {notes && <p><span className="text-muted-foreground">{t('notes')}：</span>{notes}</p>}
          </td>
        </tr>
      )}
    </>
  )
}

function LiveBadge({ n, reachable }: { n: number | undefined; reachable: boolean | undefined }) {
  const t = useT(metricDictCopy)
  if (!reachable || n === undefined) return <span className="text-12 text-muted-foreground">{t('liveUnknown')}</span>
  return n > 0
    ? <Badge size="sm" variant="success-light">{t('liveSeries', { n })}</Badge>
    : <Badge size="sm" variant="secondary">{t('liveNone')}</Badge>
}
