// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'

import { type ApiError } from '@/lib/api'
import { networkApi, type NoiseReport } from '@/lib/networkApi'
import { useT } from '@/lib/i18n'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { Busy } from '@/components/network/shared'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Pill } from '@/components/ui/Pill'

/*
 * 抖动与降噪：接口抖动（同一条链路两端合成一行）、重复告警合并建议、抑制规则建议。
 * 态势页整网看；分诊页（告警流）可以传 instance 只看一台设备。只读，建议都是给人贴的片段。
 */
export function NoisePanel({ instance }: { instance?: string }) {
  const t = useT(networkCopy)
  const [data, setData] = useState<NoiseReport | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    networkApi
      .noise('10m', instance)
      .then((r) => live && setData(r))
      .catch((e: ApiError) => live && setError(e?.message || t('loadFailed')))
    return () => {
      live = false
    }
  }, [instance, t])

  if (error) return <p className="text-sm text-destructive">{error}</p>
  if (!data) return <Busy />

  // 同一条链路两端只列一次。
  const links = [...new Map(data.flapping.map((f) => [f.link, f])).values()]

  return (
    <Frame spacing="sm">
      <FrameHeader>
        <FrameTitle className="text-xs">{t('noiseTitle')}</FrameTitle>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-4">
        <section className="flex flex-col gap-1.5">
          <h3 className="text-sm font-medium">{t('noiseFlapping')}</h3>
          {links.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t('noiseFlapEmpty')}</p>
          ) : (
            <ul className="flex flex-col gap-1 text-sm">
              {links.map((f) => (
                <li key={f.link} className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{f.instance}</span>
                  <span>{f.ifName}</span>
                  {f.ifAlias && <span className="text-muted-foreground">{f.ifAlias}</span>}
                  {f.peer && <span className="text-muted-foreground">{t('noisePeer', { peer: f.peer })}</span>}
                  <Pill tone="sev-medium">{t('noiseChanges', { n: f.changes })}</Pill>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="flex flex-col gap-1.5">
          <h3 className="text-sm font-medium">{t('noiseDuplicates')}</h3>
          {data.duplicates.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t('noiseDupEmpty')}</p>
          ) : (
            <ul className="flex flex-col gap-1 text-sm">
              {data.duplicates.map((d, i) => (
                <li key={i}>
                  {t(d.kind === 'same_device' ? 'noiseDupSameDevice' : 'noiseDupManyDevices', {
                    alertname: d.alertname, instance: d.instance ?? '', n: d.count, by: d.group_by.join(', '),
                  })}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">{t('noiseInhibit')}</h3>
          {data.inhibit_suggestions.map((s) => (
            <details key={s.id} className="rounded-lg border px-3 py-2">
              <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-sm">
                {t(`noiseInhibit_${s.id}` as NetworkKey)}
                {s.configured && <Pill tone="blue">{t('noiseInhibitConfigured')}</Pill>}
                {s.would_suppress_now > 0 && <Pill tone="sev-medium">{t('noiseInhibitSuppress', { n: s.would_suppress_now })}</Pill>}
              </summary>
              <pre className="mt-2 overflow-x-auto rounded bg-muted/50 px-3 py-2 font-mono text-xs">{s.snippet}</pre>
            </details>
          ))}
        </section>
      </FramePanel>
    </Frame>
  )
}
