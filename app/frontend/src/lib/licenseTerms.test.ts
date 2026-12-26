// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, it } from 'vitest'

import { TERMS_MARKDOWN, TERMS_VERSION } from './licenseTerms'

it('finds the version of the bundled agreement', () => {
  expect(TERMS_MARKDOWN).toContain('Commercial License Agreement')
  expect(TERMS_VERSION).toMatch(/^\d+\.\d+$/)
})
