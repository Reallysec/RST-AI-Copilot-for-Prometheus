// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, describe, expect, it, vi } from 'vitest'

// index.html ships lang="zh-CN"; the saved language has to reach <html lang> on load,
// not only when the user switches languages again.
function stubBrowser(savedLang: string) {
  const store: Record<string, string> = { 'rst.uiPrefs': JSON.stringify({ lang: savedLang }) }
  const documentElement = { lang: 'zh-CN' }
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => store[k] ?? null,
    setItem: (k: string, v: string) => {
      store[k] = v
    },
    removeItem: (k: string) => {
      delete store[k]
    },
  })
  vi.stubGlobal('document', { documentElement, cookie: '' })
  vi.stubGlobal('window', { dispatchEvent: () => true, addEventListener: () => {}, removeEventListener: () => {} })
  return documentElement
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetModules()
})

describe('document language', () => {
  it('follows the saved English choice as soon as the module loads', async () => {
    const root = stubBrowser('en')
    const { getLang } = await import('./i18n')
    expect(getLang()).toBe('en')
    expect(root.lang).toBe('en')
  })

  it('stays zh-CN for a saved Chinese choice and follows a later switch', async () => {
    const root = stubBrowser('zh')
    const { setLang } = await import('./i18n')
    expect(root.lang).toBe('zh-CN')
    setLang('en')
    expect(root.lang).toBe('en')
  })
})
