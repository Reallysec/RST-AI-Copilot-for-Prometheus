// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/** Match every whitespace-separated term against label + keywords + hint.
 *  Exported (and tested) because it is the only non-obvious logic in here. */
export function filterCommands<T extends { label: string; keywords: string; hint?: string }>(
  commands: readonly T[],
  query: string,
): T[] {
  const q = query.trim().toLowerCase()
  if (!q) return [...commands]
  const terms = q.split(/\s+/)
  return commands.filter((c) => {
    const hay = `${c.label} ${c.keywords} ${c.hint ?? ''}`.toLowerCase()
    return terms.every((term) => hay.includes(term))
  })
}
