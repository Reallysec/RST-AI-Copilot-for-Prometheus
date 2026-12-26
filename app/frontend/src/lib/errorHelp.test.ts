// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import { classifyError } from './errorHelp'
import { libCopy } from '@/locales/lib'

describe('classifyError (Prometheus errors)', () => {
  it('maps a PromQL parse error to the syntax hint, retryable', () => {
    const h = classifyError('bad_data: 1:15: parse error: unexpected right parenthesis')
    expect(h.retryable).toBe(true)
    expect([libCopy.zh.errParsing, libCopy.en.errParsing]).toContain(h.hint)
  })

  it('maps many-to-many matching to the vector-matching hint', () => {
    const h = classifyError('execution: many-to-many matching not allowed: matching labels must be unique on one side')
    expect([libCopy.zh.errMatching, libCopy.en.errMatching]).toContain(h.hint)
  })

  it('has nothing to add for an unknown message', () => {
    expect(classifyError('something else')).toEqual({ hint: null, retryable: false })
  })
})
