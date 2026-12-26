-- Stores ported from Elasticsearch `.rst_copilot_*` indices.

-- audit.py — one row per gateway action. `doc` is the full event as written
-- (what /api/audit/events returns); the columns beside it exist to filter.
CREATE TABLE IF NOT EXISTS rst_audit_events (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    action         TEXT NOT NULL,
    outcome        TEXT NOT NULL,
    username       TEXT,
    target         TEXT,
    duration_ms    INTEGER,
    doc            JSONB NOT NULL,
    forward_failed TEXT[]
);
CREATE INDEX IF NOT EXISTS rst_audit_events_ts ON rst_audit_events (ts DESC);
CREATE INDEX IF NOT EXISTS rst_audit_events_action_ts ON rst_audit_events (action, ts DESC);

-- user_state.py — per-owner / team UI state.
CREATE TABLE IF NOT EXISTS rst_user_state (
    owner      TEXT NOT NULL,
    kind       TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      JSONB,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by TEXT,
    PRIMARY KEY (owner, kind, key)
);
CREATE INDEX IF NOT EXISTS rst_user_state_kind ON rst_user_state (kind, owner, updated_at DESC);

-- analysis_store.py — archived investigation / triage / explain results.
-- created_at is epoch seconds (float), the unit the API already speaks.
CREATE TABLE IF NOT EXISTS rst_analysis (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,
    created_at    DOUBLE PRECISION NOT NULL,
    owner         TEXT,
    masking_mode  TEXT,
    degraded      BOOLEAN NOT NULL DEFAULT FALSE,
    title         TEXT,
    summary       TEXT,
    severity      TEXT,
    subject_type  TEXT,
    subject_value TEXT,
    payload       JSONB
);
CREATE INDEX IF NOT EXISTS rst_analysis_owner_created ON rst_analysis (owner, created_at DESC);
CREATE INDEX IF NOT EXISTS rst_analysis_created ON rst_analysis (created_at DESC);

-- conversation.py — multi-turn query sessions. Epoch-second timestamps.
CREATE TABLE IF NOT EXISTS rst_conversations (
    id         TEXT PRIMARY KEY,
    owner      TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    last_at    DOUBLE PRECISION NOT NULL,
    turns      JSONB NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS rst_conversations_owner_last ON rst_conversations (owner, last_at DESC);
