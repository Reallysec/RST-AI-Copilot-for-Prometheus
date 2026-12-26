// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { authOf, EMPTY_DS, keysClearedBy, sourceOf, verifyTlsOn } from './datasource-connection-state'

/*
 * bearer 压过用户名密码。两种凭据并存时「测试连接」测的是一种、网关跑的是另一种，
 * 所以表单只留一种。TLS 默认值必须和后端一致：未设置 = 校验。
 */
describe('datasource auth method', () => {
  it('从已存的值推：token（打码占位也算）> 用户名 > 无', () => {
    expect(authOf({ ...EMPTY_DS, 'prometheus.bearer_token': '<set · 12 chars>' }, 'prometheus')).toBe('bearer')
    expect(authOf({ ...EMPTY_DS, 'alertmanager.user': 'ops' }, 'alertmanager')).toBe('basic')
    expect(authOf(EMPTY_DS, 'prometheus')).toBe('none')
  })

  it('切换时清掉另一种方式的凭据', () => {
    expect(keysClearedBy('prometheus', 'bearer')).toEqual(['prometheus.user', 'prometheus.password'])
    expect(keysClearedBy('prometheus', 'basic')).toEqual(['prometheus.bearer_token'])
    expect(keysClearedBy('alertmanager', 'none')).toEqual([
      'alertmanager.user', 'alertmanager.password', 'alertmanager.bearer_token',
    ])
  })
})

describe('verifyTlsOn', () => {
  it('未设置按后端默认：校验；显式 false 才不校验', () => {
    expect(verifyTlsOn('')).toBe(true)
    expect(verifyTlsOn('  ')).toBe(true)
    expect(verifyTlsOn('False')).toBe(false)
    expect(verifyTlsOn('TRUE')).toBe(true)
  })
})

describe('sourceOf', () => {
  it('只认三个数据源前缀', () => {
    expect(sourceOf('grafana.url')).toBe('grafana')
    expect(sourceOf('prometheus.bearer_token')).toBe('prometheus')
    expect(sourceOf('masking_mode')).toBeNull()
    expect(sourceOf('es.url')).toBeNull()
  })
})
