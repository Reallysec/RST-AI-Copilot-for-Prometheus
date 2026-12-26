// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { noteText, splitBefore, versionTexts } from './releaseNotes'

const note = (version: string, zh: string, en: string) =>
  ({ version, published_at: '2026-12-24T00:00:00Z', notes_zh: zh, notes_en: en })

describe('release notes', () => {
  it('takes the other language when one is missing', () => {
    expect(noteText(note('1.0', '', 'en'), 'zh')).toBe('en')
    expect(noteText(note('1.0', '中', ''), 'en')).toBe('中')
  })

  it('takes the "before you upgrade" section out of the rest', () => {
    const zh = splitBefore('### 升级前请注意\n- 先备份\n\n### 新增\n- 甲')
    expect(zh).toEqual({ before: '- 先备份', rest: '### 新增\n- 甲' })
    const en = splitBefore('### New\n- a\n\n### Before you upgrade\n- back up\n### Fixes\n- b')
    expect(en).toEqual({ before: '- back up', rest: '### New\n- a\n\n### Fixes\n- b' })
  })

  it('drops versions without any text and keeps the order', () => {
    const out = versionTexts([note('1.2', 'b', ''), note('1.1', '', ''), note('1.0', 'a', '')], 'zh')
    expect(out.map((v) => v.version)).toEqual(['1.2', '1.0'])
    expect(out[0].date).toBe('2026-12-24')
  })
})
