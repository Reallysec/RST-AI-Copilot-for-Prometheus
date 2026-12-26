# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Delivery of AI output: config + outbox + channel providers.

Two producers feed one outbox (PostgreSQL):
  - report_scheduler       → daily / weekly / monthly network reports
  - "push this finding"    → investigation conclusions, escalated triage

Channels: Feishu, DingTalk, WeCom, email, generic webhook. Alert routing is
NOT here — that is Alertmanager's job; pushing alerts from both would page
people twice.
"""
