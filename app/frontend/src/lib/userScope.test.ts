// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const signedIn = (username: string) =>
  ({ authenticated: true, login_enabled: true, sso_enabled: false, user: { username } })
const noLogin = { authenticated: false, login_enabled: false, sso_enabled: false, user: null }

let local: Record<string, string>
let session: Record<string, string>
let server: Record<string, unknown>
let puts: Array<{ url: string; body: unknown }>
let noDatabase: boolean

function storage(data: Record<string, string>) {
  return {
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => { data[k] = v },
    removeItem: (k: string) => { delete data[k] },
  }
}

beforeEach(() => {
  local = {}
  session = {}
  server = {}
  puts = []
  noDatabase = false
  vi.resetModules()
  vi.stubGlobal('localStorage', storage(local))
  vi.stubGlobal('sessionStorage', storage(session))
  vi.stubGlobal('window', new EventTarget())
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (init?.method === 'PUT') puts.push({ url, body: JSON.parse(String(init.body)) })
    if (noDatabase) return new Response(JSON.stringify({ code: 'db_not_configured' }), { status: 503 })
    return new Response(JSON.stringify({ value: server[url] ?? null, items: [], ok: true }))
  })
})
afterEach(() => vi.unstubAllGlobals())

describe('personal cache per user', () => {
  it('keeps history, prefs, saved queries and handoffs of one user away from the next', async () => {
    const { setUserScope } = await import('./userScope')
    const history = await import('./history')
    const prefs = await import('./prefs')
    const saved = await import('./savedQueries')
    const handoff = await import('./handoff')

    setUserScope(signedIn('alice'))
    history.pushHistory({ question: 'alice question' })
    history.setPending({ question: 'alice pending' })
    prefs.savePref({ thinking: 'on' })
    await saved.addSaved({ name: 'n', question: 'alice saved', index: '' })
    handoff.setHandoff('detection-rule', { question: 'alice rule' })

    setUserScope(signedIn('bob'))
    expect(history.loadHistory()).toEqual([])
    expect(history.takePending()).toBeNull()
    expect(prefs.getPrefs()).toEqual({})
    expect(saved.listSavedLocal()).toEqual([])
    expect(handoff.takeHandoff('detection-rule')).toBeNull()

    puts.length = 0
    history.pushHistory({ question: 'bob question' })
    await vi.waitFor(() => expect(puts).toHaveLength(1))
    expect(JSON.stringify(puts)).not.toContain('alice')

    setUserScope(signedIn('alice'))
    expect(history.loadHistory().map((e) => e.question)).toEqual(['alice question'])
  })

  it('drops the old unscoped cache once the server store answers, without giving it to that user', async () => {
    local['rst-query-history'] = JSON.stringify([{ id: '1', ts: 1, question: 'whose?' }])
    local['rst.uiPrefs'] = JSON.stringify({ avatar: 'data:x' })
    local['rst-pending-question'] = 'whose?'
    const { setUserScope } = await import('./userScope')
    const { loadHistory, syncHistoryFromServer } = await import('./history')
    const { getPrefs } = await import('./prefs')
    setUserScope(signedIn('bob'))
    expect(Object.keys(local)).toContain('rst-query-history') // not confirmed yet
    await syncHistoryFromServer()
    expect(loadHistory()).toEqual([])
    expect(getPrefs()).toEqual({})
    expect(Object.keys(local)).not.toContain('rst-query-history')
    expect(Object.keys(local)).not.toContain('rst.uiPrefs')
    expect(Object.keys(local)).not.toContain('rst-pending-question')
  })

  it('keeps the old cache when the server has no database, but never shows or uploads it', async () => {
    noDatabase = true
    const old = JSON.stringify([{ id: '1', ts: 1, question: 'only copy' }])
    const oldPrefs = JSON.stringify({ avatar: 'data:only-copy' })
    local['rst-query-history'] = old
    local['rst.savedQueries'] = old
    local['rst.uiPrefs'] = oldPrefs
    const { setUserScope } = await import('./userScope')
    const history = await import('./history')
    const prefs = await import('./prefs')
    const saved = await import('./savedQueries')
    setUserScope(signedIn('bob'))
    await history.syncHistoryFromServer()
    await prefs.syncPrefsFromServer()
    expect(history.loadHistory()).toEqual([])
    expect(prefs.getPrefs()).toEqual({})
    expect(await saved.loadSaved()).toEqual([])

    noDatabase = false // a write path that does reach the server
    history.pushHistory({ question: 'bob question' })
    prefs.savePref({ thinking: 'on' })
    await vi.waitFor(() => expect(puts).toHaveLength(2))
    expect(JSON.stringify(puts)).not.toContain('only')
    expect(local).toMatchObject({ 'rst-query-history': old, 'rst.savedQueries': old, 'rst.uiPrefs': oldPrefs })
  })

  it('keeps the old cache when it cannot be moved to the shared bucket', async () => {
    const old = JSON.stringify([{ id: '1', ts: 1, question: 'ours' }])
    local['rst-query-history'] = old
    const { setUserScope } = await import('./userScope')
    localStorage.setItem = () => { throw new Error('quota') }
    setUserScope(noLogin)
    expect(local['rst-query-history']).toBe(old)
  })

  it('moves the old cache to the shared bucket on a deployment without sign-in', async () => {
    local['rst-query-history'] = JSON.stringify([{ id: '1', ts: 1, question: 'ours' }])
    const { setUserScope } = await import('./userScope')
    const { loadHistory } = await import('./history')
    setUserScope(noLogin)
    expect(loadHistory().map((e) => e.question)).toEqual(['ours'])
  })

  it('has no owner before sign-in, under password login and under SSO', async () => {
    const { ownerOf } = await import('./userScope')
    expect(ownerOf({ ...noLogin, login_enabled: true })).toBeNull()
    expect(ownerOf({ ...noLogin, sso_enabled: true })).toBeNull()
    expect(ownerOf({ ...signedIn('eve'), login_enabled: false, sso_enabled: true })).toBe('eve')
    expect(ownerOf(noLogin)).toBe('_shared')
  })
})

describe('savePref on a browser this user is new to', () => {
  it('merges the server copy first, so one change does not wipe the rest', async () => {
    server['/api/state/pref/ui'] = { avatar: 'data:bob', updatedAt: 1 }
    const { setUserScope } = await import('./userScope')
    const { savePref } = await import('./prefs')
    setUserScope(signedIn('bob'))
    savePref({ thinking: 'on' })
    await vi.waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0].body).toMatchObject({ avatar: 'data:bob', thinking: 'on' })
  })
})

describe('language', () => {
  it('follows the signed-in user, and a choice made on the login page goes to them', async () => {
    local['rst.lang'] = 'zh'
    const { setUserScope } = await import('./userScope')
    const { getLang, setLang } = await import('./i18n')
    const { getPrefs } = await import('./prefs')
    setLang('en')
    expect(getLang()).toBe('en')
    setUserScope(signedIn('bob'))
    expect(getLang()).toBe('en')
    expect(getPrefs().lang).toBe('en')

    local['rst.uiPrefs:carol'] = JSON.stringify({ lang: 'zh' })
    setUserScope(signedIn('carol'))
    expect(getLang()).toBe('zh')
  })
})
