// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

/** Whether /api/report/to-feishu got anything out. It answers 200 even when both
 * the document and the group message failed, with the reasons in `errors`. */
export function feishuDelivered(r: { doc_url: string | null; dispatched: number; errors: string[] }): boolean {
  return !!r.doc_url || r.dispatched > 0
}
