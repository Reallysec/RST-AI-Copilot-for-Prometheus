// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * The Commercial License Agreement an administrator accepts when activating a license.
 * LICENSE-COMMERCIAL.md is bundled at build time (the Dockerfile copies it for the
 * frontend stage), so it can be read on a host without internet access.
 */
import terms from '../../../../LICENSE-COMMERCIAL.md?raw'

export const TERMS_MARKDOWN: string = terms

/** The version shown, sent with the activation; the backend refuses any other
 *  (ee/license_terms.py VERSION). */
export const TERMS_VERSION = /^Version (\S+) ·/m.exec(terms)?.[1] ?? ''
