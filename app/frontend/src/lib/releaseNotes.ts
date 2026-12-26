// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReleaseNote } from '@/lib/api'
import type { Lang } from '@/lib/i18n'

/*
 * 版本说明（docs/RELEASE-NOTES.md）的前端读法。每版中英文各一份 Markdown，小节名固定。
 * 「升级前请注意」要从每一版里抽出来合并放最上面，其余按版本列。
 */
const BEFORE = /^### (?:升级前请注意|Before you upgrade)\s*$/

/** 当前语言的说明；缺这一种就用另一种。 */
export function noteText(note: ReleaseNote, lang: Lang): string {
  return lang === 'zh' ? note.notes_zh || note.notes_en : note.notes_en || note.notes_zh
}

export function splitBefore(text: string): { before: string; rest: string } {
  const before: string[] = []
  const rest: string[] = []
  let inBefore = false
  for (const line of text.split('\n')) {
    if (/^###? /.test(line)) {
      inBefore = BEFORE.test(line)
      if (inBefore) continue
    }
    ;(inBefore ? before : rest).push(line)
  }
  return { before: before.join('\n').trim(), rest: rest.join('\n').trim() }
}

export interface VersionText {
  version: string
  date: string
  before: string
  rest: string
}

/** 新的在前；两种语言都没写的版本不列。 */
export function versionTexts(notes: ReleaseNote[], lang: Lang): VersionText[] {
  return notes
    .map((n) => ({ version: n.version, date: n.published_at.slice(0, 10), ...splitBefore(noteText(n, lang)) }))
    .filter((v) => v.before || v.rest)
}
