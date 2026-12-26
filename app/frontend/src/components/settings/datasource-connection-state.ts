// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useState } from 'react'

import { api } from '@/lib/api'
import { translate } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'

/*
 * 数据源连接（Prometheus / Alertmanager / Grafana）表单的状态与纯函数。
 * 设置页的三张卡和首次安装弹窗共用。键名是后端 /api/settings 的扁平写法，
 * draft 可以直接 POST 出去。
 */

export type Source = 'prometheus' | 'alertmanager' | 'grafana'
export const SOURCES: Source[] = ['prometheus', 'alertmanager', 'grafana']

export const DS_KEYS = [
  'prometheus.url', 'prometheus.user', 'prometheus.password', 'prometheus.bearer_token', 'prometheus.verify_tls',
  'alertmanager.url', 'alertmanager.user', 'alertmanager.password', 'alertmanager.bearer_token', 'alertmanager.verify_tls',
  'grafana.url', 'grafana.datasource_uid',
] as const

export type DsKey = (typeof DS_KEYS)[number]
export type DsSettings = Record<DsKey, string>

export const EMPTY_DS = Object.fromEntries(DS_KEYS.map((k) => [k, ''])) as DsSettings

/** Grafana 只生成跳转链接，不带凭据；另外两个可以认证。 */
export function hasAuth(source: Source): source is 'prometheus' | 'alertmanager' {
  return source !== 'grafana'
}

/* TLS 校验默认值必须和后端一致：未设置 = 校验。空串按 false 解释会让「测试连接」
   不校验、实际查询校验，自签名 https 测通了却处处连不上。 */
export function verifyTlsOn(raw: string): boolean {
  const s = raw.trim().toLowerCase()
  return s === '' ? true : s === 'true'
}

/* 认证三选一。后端 bearer 压过用户名密码，两种凭据并存时测的和跑的不是同一种，
   所以切换时把另一种清空。没选过按已存的值推。 */
export type DsAuth = 'none' | 'basic' | 'bearer'

export function authOf(draft: DsSettings, source: 'prometheus' | 'alertmanager'): DsAuth {
  if (draft[`${source}.bearer_token`].trim()) return 'bearer'
  if (draft[`${source}.user`].trim()) return 'basic'
  return 'none'
}

/** 切到 `next` 时要清空的字段。 */
export function keysClearedBy(source: 'prometheus' | 'alertmanager', next: DsAuth): DsKey[] {
  const basic: DsKey[] = [`${source}.user`, `${source}.password`]
  const bearer: DsKey[] = [`${source}.bearer_token`]
  if (next === 'basic') return bearer
  if (next === 'bearer') return basic
  return [...basic, ...bearer]
}

export function useDsAuth(
  draft: DsSettings,
  source: 'prometheus' | 'alertmanager',
  patch: (k: DsKey, v: string) => void,
) {
  const [chosen, setChosen] = useState<DsAuth | null>(null)
  const auth = chosen ?? authOf(draft, source)

  function choose(next: DsAuth) {
    if (next === auth) return
    setChosen(next)
    for (const k of keysClearedBy(source, next)) patch(k, '')
  }

  return { auth, choose, reset: () => setChosen(null) }
}

/* `idle` 不等于「连不上」—— 它是「这套参数还没验证过」。 */
export type DsTestState =
  | { phase: 'idle' }
  | { phase: 'testing' }
  | { phase: 'ok'; version?: string }
  | { phase: 'failed'; error: string }

export function useDsProbe(source: Source) {
  const [test, setTest] = useState<DsTestState>({ phase: 'idle' })

  const probe = useCallback(async (req: Omit<Parameters<typeof api.testDatasource>[0], 'source'>) => {
    setTest({ phase: 'testing' })
    try {
      const r = await api.testDatasource({ source, ...req })
      setTest(r.ok
        ? { phase: 'ok', version: r.version }
        : { phase: 'failed', error: r.error ?? translate(settingsCopy, 'errConnect') })
    } catch (e) {
      // 探活本身失败（网关不可达 / 无管理员权限）对操作者是同一句话：这套参数现在不能用。
      setTest({ phase: 'failed', error: e instanceof Error ? e.message : String(e) })
    }
  }, [source])

  /** 用当前 draft 探一次。 */
  const probeDraft = useCallback((draft: DsSettings) => {
    if (!hasAuth(source)) return probe({ url: draft['grafana.url'] })
    return probe({
      url: draft[`${source}.url`],
      user: draft[`${source}.user`],
      password: draft[`${source}.password`],
      bearer_token: draft[`${source}.bearer_token`],
      verify_tls: verifyTlsOn(draft[`${source}.verify_tls`]),
    })
  }, [probe, source])

  return { test, setTest, probe, probeDraft }
}

/** 这个键属于哪个数据源（不是数据源键返回 null）。 */
export function sourceOf(key: string): Source | null {
  const head = key.split('.')[0]
  return (SOURCES as string[]).includes(head) ? (head as Source) : null
}
