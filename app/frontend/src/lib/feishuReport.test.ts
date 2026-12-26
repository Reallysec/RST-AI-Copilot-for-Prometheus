// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { feishuDelivered } from './feishuReport'

describe('feishuDelivered', () => {
  it('counts a document or a group message as sent, even with an error beside it', () => {
    expect(feishuDelivered({ doc_url: 'https://x', dispatched: 0, errors: ['group failed'] })).toBe(true)
    expect(feishuDelivered({ doc_url: null, dispatched: 1, errors: [] })).toBe(true)
  })
  it('a 200 that only carries errors, or nothing at all, is not sent', () => {
    expect(feishuDelivered({ doc_url: null, dispatched: 0, errors: ['Cloud doc: 403', 'no target'] })).toBe(false)
    expect(feishuDelivered({ doc_url: null, dispatched: 0, errors: [] })).toBe(false)
  })
})
