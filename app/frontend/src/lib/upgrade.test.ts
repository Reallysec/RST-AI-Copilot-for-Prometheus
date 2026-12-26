// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { emitUpgradeNeeded } from '@/lib/api'
import { ENTERPRISE_FEATURES } from '@/lib/features'
import { upgradeCopy } from '@/locales/upgrade'

describe('emitUpgradeNeeded', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('fires only for Enterprise-feature 403s', () => {
    expect(emitUpgradeNeeded(403, { code: 'feature_needs_enterprise', params: { feature: 'capacity_forecast' } })).toBe(true)
    expect(emitUpgradeNeeded(403, { code: 'incident_report_needs_enterprise' })).toBe(true)
    // 权限不够（不是许可不够）、非 403、没带 code 的老错误、不认识的功能都不弹升级框。
    expect(emitUpgradeNeeded(403, { code: 'admin_required' })).toBe(false)
    expect(emitUpgradeNeeded(500, { code: 'feature_needs_enterprise', params: { feature: 'capacity_forecast' } })).toBe(false)
    expect(emitUpgradeNeeded(403, 'Forbidden')).toBe(false)
    expect(emitUpgradeNeeded(403, { code: 'feature_needs_enterprise', params: { feature: 'alert_triage' } })).toBe(false)
    expect(emitUpgradeNeeded(403, { code: 'feature_needs_enterprise' })).toBe(false)
  })

  it('tells the dialog which feature it is', () => {
    const dispatchEvent = vi.fn()
    vi.stubGlobal('window', { dispatchEvent })
    emitUpgradeNeeded(403, { code: 'incident_report_needs_enterprise' })
    emitUpgradeNeeded(403, { code: 'feature_needs_enterprise', params: { feature: 'sso_oidc' } })
    expect(dispatchEvent.mock.calls.map(([e]) => (e as CustomEvent).detail.feature)).toEqual(['incident_report', 'sso_oidc'])
  })
})

describe('upgradeCopy', () => {
  it('has a name and a description for every Enterprise feature, in both languages', () => {
    for (const lang of ['zh', 'en'] as const) {
      const copy: Record<string, string> = upgradeCopy[lang]
      for (const id of ENTERPRISE_FEATURES) {
        expect(copy[`fName_${id}`], `${lang} fName_${id}`).toBeTruthy()
        expect(copy[`fDesc_${id}`], `${lang} fDesc_${id}`).toBeTruthy()
      }
    }
  })
})
