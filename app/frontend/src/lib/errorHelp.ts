// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { libCopy, type LibKey } from '@/locales/lib'

/*
 * Frontend error classifier. The gateway passes Prometheus/LLM error messages
 * through, but a raw `bad_data: 1:12: parse error` means little to an operator. This maps the common substrings to a short
 * hint (looked up in the current UI language) plus whether an AI "fix it with
 * the error" retry makes sense.
 *
 * It never changes the original message — it only adds guidance beside it.
 */

export interface ErrorHelp {
  /** One-line cause/advice in the current UI language, or null when we have
      nothing to add. */
  hint: string | null
  /** True when re-running generation with the error fed back is likely to help. */
  retryable: boolean
}

interface Rule {
  test: RegExp
  hintKey: LibKey
  retryable?: boolean
}

// Ordered — first match wins, so put the specific patterns before the generic.
const RULES: Rule[] = [
  {
    test: /many-to-many matching not allowed|found duplicate series|vector cannot contain metrics with the same labelset/i,
    hintKey: 'errMatching',
    retryable: true,
  },
  {
    test: /too many samples|exceeded maximum resolution|query processing would load/i,
    hintKey: 'errTooManySamples',
    retryable: true,
  },
  {
    test: /parse error|syntax error|unexpected (?:character|identifier|end of input|<)|unknown function/i,
    hintKey: 'errParsing',
    retryable: true,
  },
  {
    test: /bad_data|invalid parameter|cannot parse .* to a valid/i,
    hintKey: 'errBadData',
    retryable: true,
  },
  {
    test: /PromQL 校验失败|只读|read[- ]?only|forbidden (?:promql|operation)/i,
    hintKey: 'errReadOnly',
    retryable: true,
  },
  {
    // 请求过于频繁 is the gateway's own 429 text (backend/rate_limit.py). It used
    // to answer in English, which `too many requests` caught; without this the
    // rule stopped matching the moment that message was translated.
    test: /\b429\b|rate.?limit|too many requests|请求过于频繁|quota|配额/i,
    hintKey: 'errRateLimited',
    retryable: false,
  },
  {
    test: /timed? ?out|timeout|deadline/i,
    hintKey: 'errTimeout',
    retryable: false,
  },
  {
    test: /revoked|FeatureLocked|license|未激活|expired/i,
    hintKey: 'errLicense',
    retryable: false,
  },
  {
    test: /failed to fetch|networkerror|econnrefused|502|503|504|gateway/i,
    hintKey: 'errUnreachable',
    retryable: false,
  },
]

export function classifyError(message: string | null | undefined): ErrorHelp {
  const msg = (message ?? '').toString()
  if (!msg.trim()) return { hint: null, retryable: false }
  for (const r of RULES) {
    if (r.test.test(msg))
      return { hint: translate(libCopy, r.hintKey), retryable: !!r.retryable }
  }
  return { hint: null, retryable: false }
}
