-- Delivery stream: report archive, notify config, notify outbox.

-- reports.py / report_scheduler.py — every generated report (scheduled or on
-- demand). A scheduled one carries (period, boundary_key); the partial unique
-- index is the multi-replica claim: only one row per boundary can exist.
CREATE TABLE IF NOT EXISTS rst_reports (
    id           BIGSERIAL PRIMARY KEY,
    period       TEXT NOT NULL,
    source       TEXT NOT NULL DEFAULT 'manual',   -- manual | scheduled
    boundary_key TEXT,
    status       TEXT NOT NULL DEFAULT 'complete', -- pending (claim) | complete
    claimed_at   TIMESTAMPTZ,
    claim_token  TEXT,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    start_at     TIMESTAMPTZ,
    end_at       TIMESTAMPTZ,
    label        TEXT,
    created_by   TEXT,
    summary      JSONB,
    health       JSONB,
    degraded     JSONB,
    markdown     TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS rst_reports_boundary
    ON rst_reports (period, boundary_key) WHERE boundary_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS rst_reports_generated ON rst_reports (generated_at DESC);

-- notify/config.py — one JSON document (targets, SMTP, schedule). `version`
-- is the optimistic-concurrency token: a save that read version N only lands
-- while the row is still at N.
CREATE TABLE IF NOT EXISTS rst_notify_config (
    id         TEXT PRIMARY KEY,
    doc        JSONB NOT NULL,
    version    INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- notify/outbox.py — one row per (kind, ref, target). The id is deterministic,
-- so enqueue is idempotent (ON CONFLICT DO NOTHING). Secrets stay encrypted.
CREATE TABLE IF NOT EXISTS rst_notify_deliveries (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,                  -- report | finding
    channel         TEXT NOT NULL,
    ref             TEXT NOT NULL,
    target_id       TEXT NOT NULL,
    target_name     TEXT,
    webhook_url_enc TEXT NOT NULL DEFAULT '',
    secret_enc      TEXT NOT NULL DEFAULT '',
    recipients      JSONB NOT NULL DEFAULT '[]'::jsonb,
    body            JSONB NOT NULL,
    status          TEXT NOT NULL DEFAULT 'queued', -- queued | sending | failed | sent | dead
    attempts        INTEGER NOT NULL DEFAULT 0,
    max_attempts    INTEGER NOT NULL DEFAULT 6,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    claimed_at      TIMESTAMPTZ,
    claim_token     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at         TIMESTAMPTZ,
    last_error      TEXT NOT NULL DEFAULT '',
    last_error_en   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS rst_notify_deliveries_due ON rst_notify_deliveries (status, next_attempt_at);
CREATE INDEX IF NOT EXISTS rst_notify_deliveries_updated ON rst_notify_deliveries (updated_at DESC);
