// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { beforeEach, describe, expect, it } from 'vitest'

import type { ReleaseNote } from '@/lib/api'
import { setLang } from '@/lib/i18n'
import { ReleaseNotes } from './release-notes'

/*
 * 「升级前请注意」只在更新前有用。更新后提示和更新记录里已经升级完了，不再显示，
 * 只列各版本带来了什么。
 */
const note: ReleaseNote = {
  version: '1.3.0',
  published_at: '2026-12-26T00:00:00Z',
  notes_zh: '### 升级前请注意\n\n- 先替换脚本\n\n### 修复\n\n- 修复了 C',
  notes_en: '',
}

describe('ReleaseNotes', () => {
  beforeEach(() => setLang('zh'))

  it('shows "before you upgrade" before an update', () => {
    const html = renderToStaticMarkup(<ReleaseNotes notes={[note]} />)
    expect(html).toContain('先替换脚本')
    expect(html.indexOf('先替换脚本')).toBeLessThan(html.indexOf('修复了 C'))
  })

  it('leaves it out once the update is done', () => {
    const html = renderToStaticMarkup(<ReleaseNotes notes={[note]} before={false} />)
    expect(html).not.toContain('升级前请注意')
    expect(html).not.toContain('先替换脚本')
    expect(html).toContain('修复了 C')
  })

  it('drops a version that had only "before you upgrade" once it is hidden', () => {
    const only: ReleaseNote = { ...note, notes_zh: '### 升级前请注意\n\n- 先替换脚本' }
    const html = renderToStaticMarkup(<ReleaseNotes notes={[only]} before={false} />)
    expect(html).not.toContain('1.3.0')
    expect(html).toBe('')
  })
})
