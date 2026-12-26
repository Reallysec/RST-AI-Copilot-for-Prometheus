// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it } from 'vitest'

import { getLang, setLang, uiLocale } from './i18n'

const initial = getLang()
afterEach(() => setLang(initial))

describe('uiLocale', () => {
  it('follows the UI language, not the browser', () => {
    setLang('zh')
    expect(uiLocale()).toBe('zh-CN')
    expect(new Date(2026, 11, 4).toLocaleDateString(uiLocale())).toBe('2026/12/4')
    setLang('en')
    expect(uiLocale()).toBe('en-US')
    expect(new Date(2026, 11, 4).toLocaleDateString(uiLocale())).toBe('12/4/2026')
  })
})

// 不传 locale 的 toLocale*String() 按浏览器语言格式化，界面是中文、浏览器是英文时
// 日期会变成英文格式。新代码要传 uiLocale()。
describe('source', () => {
  it('passes a locale to every toLocaleString / toLocaleDateString / toLocaleTimeString', () => {
    const src = fileURLToPath(new URL('..', import.meta.url))
    const files: string[] = []
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const p = join(dir, name)
        if (statSync(p).isDirectory()) walk(p)
        else if (/\.tsx?$/.test(name) && !/\.test\./.test(name)) files.push(p)
      }
    }
    walk(src)
    const bare = /\.toLocale(?:Date|Time)?String\((?:\)|undefined\b|\[\])/
    const offenders = files.filter((f) => bare.test(readFileSync(f, 'utf8'))).map((f) => relative(src, f))
    expect(offenders).toEqual([])
  })
})
