// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute } from '@tanstack/react-router'

import { FeatureGate } from '@/components/license/feature-gate'
import { CapacityPage } from '@/pages/CapacityPage'

export const Route = createFileRoute('/_app/capacity')({
  component: () => (
    <FeatureGate feature="capacity_forecast">
      <CapacityPage />
    </FeatureGate>
  ),
})
