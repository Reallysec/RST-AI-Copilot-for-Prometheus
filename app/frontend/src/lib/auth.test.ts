// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { canSignOut, type MeResponse } from './auth'

function me(over: Partial<MeResponse>): MeResponse {
  return {
    authenticated: true, login_enabled: true, sso_enabled: false, is_admin: false,
    role: null, multi_user: false, user: null, ...over,
  }
}

describe('canSignOut', () => {
  it('offers sign-out for a password session', () => {
    expect(canSignOut(me({}))).toBe(true)
  })

  it('offers it under SSO only when the gateway gives a logout URL', () => {
    const sso = { login_enabled: false, sso_enabled: true }
    expect(canSignOut(me({ ...sso, logout_url: '/oauth2/sign_out?rd=https://idp/logout' }))).toBe(true)
    expect(canSignOut(me({ ...sso }))).toBe(false)
  })

  it('hides it when nobody is signed in or the deployment has no login at all', () => {
    expect(canSignOut(me({ authenticated: false }))).toBe(false)
    expect(canSignOut(me({ login_enabled: false }))).toBe(false)
    expect(canSignOut(null)).toBe(false)
  })
})
