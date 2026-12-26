// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

/* 英文界面缺键会悄悄回落到中文（Bundle.en 是 Partial）—— 这里把它变成红灯。 */
const modules = import.meta.glob<Record<string, unknown>>('./*.ts', { eager: true })

const bundles = Object.entries(modules).flatMap(([file, mod]) =>
  Object.entries(mod)
    .filter(([, v]) => v && typeof v === 'object' && 'zh' in v && 'en' in v)
    .map(([name, v]) => [`${file}#${name}`, v as { zh: Record<string, string>; en: Record<string, string> }] as const),
)

describe('locale bundles', () => {
  it('finds the bundles', () => {
    expect(bundles.length).toBeGreaterThan(10)
  })

  it.each(bundles)('%s has an English value for every key', (_name, bundle) => {
    const missing = Object.keys(bundle.zh).filter((k) => !bundle.en[k])
    expect(missing).toEqual([])
  })
})
