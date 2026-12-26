# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit action names — the one list every stream writes with.

`audit.write_event(<action>, ...)` takes one of these. The audit page labels
them through `ACTION_KEY` in frontend/src/locales/audit.ts; test_audit_actions
fails when a backend call site uses a name that is not here, or a name here has
no label. Add the name here (and its label) before using it.

Names are `<object>_<verb>`, lower snake case, stable once shipped: they are
what an exported audit log or a SIEM rule filters on.
"""
from __future__ import annotations

# ── Model calls (aicore) ────────────────────────────────────────────────
GENERATE = "generate"                 # NL → PromQL
EXECUTE = "execute"                   # run a query against Prometheus
EXPLAIN_RESULT = "explain_result"
EXPLAIN_SERIES = "explain_series"     # explain one Prometheus series
INVESTIGATE_ALERT = "investigate_alert"
KB_UPLOAD = "kb_upload"               # knowledge base: document added
KB_DELETE = "kb_delete"
KB_IMPORT_CONTENT_PACK = "kb_import_content_pack"  # content-pack runbooks (re)imported
INCIDENT_REPORT = "incident_report"

# ── Accounts & sessions (platform) ──────────────────────────────────────
LOGIN = "login"
LOGOUT = "logout"
PASSWORD_CHANGE = "password_change"
EULA_ACCEPT = "eula_accept"          # no longer written; older events keep their label
LICENSE_TERMS_ACCEPT = "license_terms_accept"  # commercial license, on activation
USER_CREATE = "user_create"
USER_UPDATE = "user_update"
USER_DELETE = "user_delete"

# ── License, settings, AI settings, updates (platform) ──────────────────
LICENSE_ACTIVATE = "license_activate"
LICENSE_DEACTIVATE = "license_deactivate"
LICENSE_RELOAD = "license_reload"
SETTINGS_SAVE = "settings_save"
DATASOURCE_TEST = "datasource_test"   # Prometheus / Alertmanager / Grafana connection test
LLM_PROVIDERS_SAVE = "llm_providers_save"
EMBEDDING_SAVE = "embedding_save"
FAILED_CASE_DELETE = "failed_case_delete"
CONTENT_APPLY = "content_apply"
CONTENT_ROLLBACK = "content_rollback"
RELEASE_STAGED = "release_staged"

# ── Alerts (alerts stream) — reserved ───────────────────────────────────
TRIAGE_BATCH = "triage_batch"
TRIAGE_ESCALATE = "triage_escalate"
RULE_GENERATE = "rule_generate"       # alert rule drafted by the model
RULE_DEPLOY = "rule_deploy"           # approved and written back + reloaded
RULE_ROLLBACK = "rule_rollback"
SILENCE_CREATE = "silence_create"
SILENCE_EXPIRE = "silence_expire"
RULE_SUBMIT = "rule_submit"           # rule submitted for approval
RULE_REJECT = "rule_reject"
RULE_REMOVE = "rule_remove"           # active rule taken out (file rewritten + reload)
RULE_PACK_INSTALL = "rule_pack_install"
RULE_PACK_UNINSTALL = "rule_pack_uninstall"
RULE_PACK_TOGGLE = "rule_pack_toggle"  # one rule of the network pack switched on/off
ALERT_ACK = "alert_ack"               # first human action on alerts (MTTA)
STATE_PUT = "state_put"               # team-shared disposition written (triage / alerts)

# ── Network (network stream; network/routes.py) ─────────────────────────
NETWORK_DEVICE_CREATE = "network_device_create"
NETWORK_DEVICE_UPDATE = "network_device_update"
NETWORK_DEVICE_DELETE = "network_device_delete"
NETWORK_INTERFACE_POLICY = "network_interface_policy"
NETWORK_DISCOVER = "network_discover"
NETWORK_INVENTORY_IMPORT = "network_inventory_import"
NETWORK_CAPACITY_SET = "network_capacity_set"
NETWORK_CAPACITY_DELETE = "network_capacity_delete"
PLATFORM_CHECKUP = "platform_checkup"
PLATFORM_INTERPRET = "platform_interpret"

# ── Delivery (reports / notify stream) ──────────────────────────────────
REPORT_GENERATE = "report_generate"
NOTIFY_SEND = "notify_send"           # push AI output (finding, investigation report)
NOTIFY_SCHEDULE_SAVE = "notify_schedule_save"
NOTIFY_TARGET_SAVE = "notify_target_save"
NOTIFY_TARGET_DELETE = "notify_target_delete"
NOTIFY_TARGET_TEST = "notify_target_test"
NOTIFY_SMTP_SAVE = "notify_smtp_save"
NOTIFY_DELIVERY_RETRY = "notify_delivery_retry"

# ── Inherited from the Elastic edition; drop each once its module is ported ──
EXPLAIN_LOG = "explain_log"
FIELD_DICT = "field_dict"

ALL = frozenset(v for k, v in dict(globals()).items() if k.isupper() and isinstance(v, str))
