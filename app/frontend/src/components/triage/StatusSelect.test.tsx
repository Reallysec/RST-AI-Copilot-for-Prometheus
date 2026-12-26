// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { StatusSelect } from './StatusSelect'

const me = vi.hoisted(() => ({ role: 'viewer' }))
vi.mock('@/lib/auth', () => ({ useMe: () => ({ role: me.role, is_admin: false }) }))
afterEach(() => { me.role = 'viewer' })

const html = () => renderToStaticMarkup(<StatusSelect status="open" onStatus={() => {}} label="Status" />)

describe('StatusSelect', () => {
  it('is locked for a viewer and says why', () => {
    expect(html()).toContain('aria-disabled="true"')
    expect(html()).toMatch(/title="[^"]+"/)
  })
  it('is open to an operator', () => {
    me.role = 'operator'
    expect(html()).not.toContain('aria-disabled="true"')
  })
})
