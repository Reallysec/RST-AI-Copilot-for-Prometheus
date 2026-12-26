// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute } from '@tanstack/react-router'

import { NetworkPosturePage } from '@/pages/NetworkPosturePage'

export const Route = createFileRoute('/_app/posture')({
  component: NetworkPosturePage,
})
