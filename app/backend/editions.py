# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Enterprise feature IDs — the one place they are defined.

The license server puts these IDs in a license's `features`; the gateway gates
on them (feature_unlock, license_state) and the frontend mirrors them in
`src/lib/features.ts` (a test keeps the two in step). Everything not listed
here is in the open source edition: no license, no gate, no feature ID.
"""
from __future__ import annotations

# Saves the team labour.
AGENTIC_INVESTIGATION = "agentic_investigation"
INCIDENT_REPORT = "incident_report"
SCHEDULED_REPORTS = "scheduled_reports"
CAPACITY_FORECAST = "capacity_forecast"

# Identity, compliance, availability.
SSO_OIDC = "sso_oidc"
AUDIT_FORWARDING = "audit_forwarding"
LLM_FAILOVER = "llm_failover"
OFFLINE_ISSUANCE = "offline_issuance"

ENTERPRISE_FEATURES = (
    AGENTIC_INVESTIGATION, INCIDENT_REPORT, SCHEDULED_REPORTS, CAPACITY_FORECAST,
    SSO_OIDC, AUDIT_FORWARDING, LLM_FAILOVER, OFFLINE_ISSUANCE,
)
