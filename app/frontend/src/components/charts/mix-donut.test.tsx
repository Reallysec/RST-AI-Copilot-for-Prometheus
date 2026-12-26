// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { MixDonut } from './mix-donut'

describe('MixDonut', () => {
  it('does not redefine a theme colour that shares its name with a slice key', () => {
    const html = renderToStaticMarkup(
      <MixDonut
        title="Severity"
        centerLabel="Total"
        slices={[{ key: 'warning', name: 'Warning', count: 3, color: 'var(--color-warning)' }]}
      />,
    )
    expect(html).toContain('data-chart=')
    expect(html).not.toContain('--color-warning:')
  })
})
