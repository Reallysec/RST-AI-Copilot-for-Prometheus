-- Alert closed loop (alerts stream): alert history mirrored from Alertmanager,
-- Copilot-managed alerting rules with their version history, and the network
-- rule pack's per-rule switches.

-- alerts/store.py — one row per Alertmanager alert fingerprint. Alertmanager
-- only knows what is active right now; this keeps the history (resolved_at) so
-- the alerts page can show what fired in the last day and count it.
CREATE TABLE IF NOT EXISTS rst_alerts (
    fingerprint   TEXT PRIMARY KEY,
    alertname     TEXT NOT NULL,
    severity      TEXT NOT NULL,
    instance      TEXT,
    labels        JSONB NOT NULL,
    annotations   JSONB NOT NULL DEFAULT '{}'::jsonb,
    state         TEXT NOT NULL,            -- active | suppressed | resolved
    silenced_by   JSONB NOT NULL DEFAULT '[]'::jsonb,
    inhibited_by  JSONB NOT NULL DEFAULT '[]'::jsonb,
    starts_at     TIMESTAMPTZ NOT NULL,
    ends_at       TIMESTAMPTZ,
    generator_url TEXT,
    first_seen    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen     TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS rst_alerts_starts ON rst_alerts (starts_at DESC);
CREATE INDEX IF NOT EXISTS rst_alerts_state ON rst_alerts (state, starts_at DESC);

-- alert_rules.py — rules generated / written in the Copilot. `rule` is the
-- Prometheus rule object ({alert|record, expr, for, labels, annotations}).
CREATE TABLE IF NOT EXISTS rst_alert_rules (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL,             -- alerting | recording
    rule         JSONB NOT NULL,
    status       TEXT NOT NULL,             -- pending | active | rejected | removed
    source       TEXT,                      -- generated | manual
    question     TEXT,
    created_by   TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by  TEXT,
    reviewed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS rst_alert_rules_status ON rst_alert_rules (status, created_at DESC);

-- Every successful write of the generated-rules file. `rule_ids` is the active
-- set at that point; rollback re-activates exactly that set.
CREATE TABLE IF NOT EXISTS rst_alert_rule_versions (
    version     BIGSERIAL PRIMARY KEY,
    action      TEXT NOT NULL,              -- approve | remove | rollback
    rule_ids    JSONB NOT NULL,
    content     TEXT NOT NULL,
    actor       TEXT,
    note        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- rule_pack.py — rules switched off in the network rule pack (absent = on),
-- and what was last installed.
CREATE TABLE IF NOT EXISTS rst_rule_pack_state (
    pack        TEXT NOT NULL,
    rule_key    TEXT NOT NULL,
    enabled     BOOLEAN NOT NULL,
    updated_by  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (pack, rule_key)
);
CREATE TABLE IF NOT EXISTS rst_rule_pack_installs (
    id           BIGSERIAL PRIMARY KEY,
    pack         TEXT NOT NULL,
    sha256       TEXT NOT NULL,
    rule_count   INTEGER NOT NULL,
    actor        TEXT,
    installed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
