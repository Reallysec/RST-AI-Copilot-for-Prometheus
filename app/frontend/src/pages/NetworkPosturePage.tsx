// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  BellRingIcon, Clock01Icon, Link01Icon, Loading03Icon, RefreshCwIcon, Wifi01Icon,
} from '@hugeicons/core-free-icons'

import { type ApiError } from '@/lib/api'
import { isSectionError, networkApi, type Availability, type Posture } from '@/lib/networkApi'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { networkCopy } from '@/locales/network'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { NoisePanel } from '@/components/network/NoisePanel'
import { Busy, IfaceTopTable } from '@/components/network/shared'
import { duration, pct } from '@/lib/networkFormat'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/Pill'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/*
 * 网络运行态势：一屏回答「网现在好不好」。四格 KPI（可达率、SNMP 采集、链路、告警），
 * 下面三张 TOP 表和两张「坏了的」清单。每一块后端单独算、单独降级，所以这里每块
 * 也单独显示错误，不让一条失败的查询把整页变空。
 */

function avail(s: Posture['reachability']['icmp']): Availability | null {
  return isSectionError(s) ? null : s
}

export function NetworkPosturePage() {
  const t = useT(networkCopy)
  const [data, setData] = useState<Posture | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setData(await networkApi.posture())
    } catch (e) {
      setError((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  const cards = useMemo<MetricCardData[]>(() => {
    if (!data) return []
    const icmp = avail(data.reachability.icmp)
    const snmp = avail(data.reachability.snmp)
    const links = isSectionError(data.links) ? null : data.links
    const alerts = isSectionError(data.alerts) ? null : data.alerts
    const tone = (ratio: number | null | undefined) =>
      ratio == null ? 'info' : ratio >= 0.999 ? 'success' : ratio >= 0.95 ? 'warning' : 'destructive'
    return [
      {
        id: 'reach',
        title: t('posReach'),
        detail: icmp ? t('posReachDetail', { up: icmp.up, total: icmp.total }) : t('posNoData'),
        value: icmp?.ratio != null ? pct(icmp.ratio) : t('none'),
        tone: tone(icmp?.ratio),
        icon: <HugeiconsIcon icon={Wifi01Icon} strokeWidth={2} aria-hidden="true" />,
      },
      {
        id: 'snmp',
        title: t('posSnmp'),
        detail: snmp ? t('posSnmpDetail', { up: snmp.up, total: snmp.total }) : t('posNoData'),
        value: snmp?.ratio != null ? pct(snmp.ratio) : t('none'),
        tone: tone(snmp?.ratio),
        icon: <HugeiconsIcon icon={Clock01Icon} strokeWidth={2} aria-hidden="true" />,
      },
      {
        id: 'links',
        title: t('posLinks'),
        detail: links ? t('posLinksDetail', { down: links.total - links.up }) : t('posNoData'),
        value: links ? `${links.up}/${links.total}` : t('none'),
        tone: links ? (links.up === links.total ? 'success' : 'destructive') : 'info',
        icon: <HugeiconsIcon icon={Link01Icon} strokeWidth={2} aria-hidden="true" />,
      },
      {
        id: 'alerts',
        title: t('posAlerts'),
        detail: alerts ? t('posAlertsDetail', { critical: alerts.critical, warning: alerts.warning }) : t('posNoData'),
        value: alerts ? String(alerts.total) : t('none'),
        tone: alerts ? (alerts.critical > 0 ? 'destructive' : alerts.warning > 0 ? 'warning' : 'success') : 'info',
        icon: <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} aria-hidden="true" />,
      },
    ]
  }, [data, t])

  const sectionErr = (s: unknown) => (isSectionError(s as never) ? (s as { error: string }).error : undefined)
  const list = <T,>(s: T[] | { error: string }) => (Array.isArray(s) ? s : null)

  const devicesDown = data
    ? [...new Set([...(avail(data.reachability.icmp)?.down ?? []), ...(avail(data.reachability.snmp)?.down ?? [])])]
    : []
  const linksDown = data && !isSectionError(data.links) ? data.links.down : []
  const alerts = data && !isSectionError(data.alerts) ? data.alerts : null

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('posTitle')}
        actions={
          <Button onClick={() => void load()} disabled={loading}>
            <HugeiconsIcon
              icon={loading ? Loading03Icon : RefreshCwIcon}
              strokeWidth={2}
              className={cn('size-4', loading && 'animate-spin')}
            />
            {t('refresh')}
          </Button>
        }
      />
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {!data && loading && <Busy />}
      {data && (
        <>
          <MetricGrid cards={cards} />

          <div className="grid gap-3 @3xl:grid-cols-2">
            <Frame spacing="sm">
              <FrameHeader>
                <FrameTitle className="text-xs">{t('posDevicesDown')}</FrameTitle>
              </FrameHeader>
              <FramePanel>
                {devicesDown.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t('posAllUp')}</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {devicesDown.map((d) => <Pill key={d} tone="sev-high">{d}</Pill>)}
                  </div>
                )}
              </FramePanel>
            </Frame>
            <Frame spacing="sm">
              <FrameHeader>
                <FrameTitle className="text-xs">{t('posLinksDown')}</FrameTitle>
              </FrameHeader>
              <FramePanel>
                {linksDown.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t('posAllUp')}</p>
                ) : (
                  <ul className="flex flex-col gap-1 text-sm">
                    {linksDown.map((l) => (
                      <li key={`${l.instance}-${l.ifName}`}>
                        <span className="font-medium">{l.instance}</span> {l.ifName}
                        {l.ifAlias ? <span className="text-muted-foreground"> · {l.ifAlias}</span> : null}
                      </li>
                    ))}
                  </ul>
                )}
              </FramePanel>
            </Frame>
          </div>

          <div className="grid gap-3 @5xl:grid-cols-3">
            <IfaceTopTable title={t('posUtilTop')} rows={list(data.utilization_top)} format={(v) => pct(v)} error={sectionErr(data.utilization_top)} />
            <IfaceTopTable title={t('posErrorsTop')} rows={list(data.errors_top)} format={(v) => pct(v, 3)} error={sectionErr(data.errors_top)} />
            <IfaceTopTable title={t('posDiscardsTop')} rows={list(data.discards_top)} format={(v) => pct(v, 3)} error={sectionErr(data.discards_top)} />
          </div>

          <div className="grid gap-3 @3xl:grid-cols-2">
            <Frame spacing="sm">
              <FrameHeader>
                <FrameTitle className="text-xs">{t('posTopAlerts')}</FrameTitle>
              </FrameHeader>
              <FramePanel>
                {!alerts || alerts.by_alertname.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t('posNoData')}</p>
                ) : (
                  <ul className="flex flex-col gap-1 text-sm">
                    {alerts.by_alertname.map(([name, n]) => (
                      <li key={name} className="flex justify-between gap-2">
                        <span className="truncate">{name}</span>
                        <span className="tabular-nums text-muted-foreground">{n}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </FramePanel>
            </Frame>
            <Frame spacing="sm">
              <FrameHeader>
                <FrameTitle className="text-xs">{t('posMtta')} / {t('posMttr')}</FrameTitle>
              </FrameHeader>
              <FramePanel className="flex flex-col gap-1 text-sm">
                {isSectionError(data.mtt) ? (
                  <p className="text-sm text-destructive">{data.mtt.error}</p>
                ) : (
                  <>
                    <p className="text-xs text-muted-foreground">
                      {t('posMttWindow', { h: data.mtt.window_hours })} ·{' '}
                      {t('posMttCounts', { total: data.mtt.total, acked: data.mtt.acked, resolved: data.mtt.resolved })}
                    </p>
                    {/* 原来每行都把「MTTA」「MTTR」念一遍；改成有列头的表，行里只剩数字。 */}
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{t('posMttSeverity')}</TableHead>
                          <TableHead className="text-right">{t('posMtta')}</TableHead>
                          <TableHead className="text-right">{t('posMttr')}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {[{ key: t('posMttAll'), ...data.mtt }, ...data.mtt.by_severity.map((g) => ({ ...g, key: g.key || '—' }))].map((g) => (
                          <TableRow key={g.key}>
                            <TableCell className="truncate">{g.key}</TableCell>
                            <TableCell className="text-right tabular-nums">
                              {g.mtta_seconds != null ? duration(t, g.mtta_seconds) : t('none')}
                            </TableCell>
                            <TableCell className="text-right tabular-nums">
                              {g.mttr_seconds != null ? duration(t, g.mttr_seconds) : t('none')}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    {data.mtt.total === 0 && <p className="text-xs text-muted-foreground">{t('posMttNone')}</p>}
                  </>
                )}
              </FramePanel>
            </Frame>
          </div>

          <NoisePanel />
        </>
      )}
    </div>
  )
}
