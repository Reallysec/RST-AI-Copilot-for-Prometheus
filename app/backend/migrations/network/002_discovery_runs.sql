-- Scheduled auto-discovery (D14): one row holding the last run.
-- started_at doubles as the claim: a replica runs the hourly discovery only if
-- it moves started_at forward with a conditional UPDATE, so N replicas run it once.

CREATE TABLE IF NOT EXISTS net_discovery_state (
    id           SMALLINT PRIMARY KEY CHECK (id = 1),
    started_at   TIMESTAMPTZ,
    finished_at  TIMESTAMPTZ,
    trigger      TEXT NOT NULL DEFAULT '',   -- scheduled / manual
    ok           BOOLEAN,
    result       JSONB,                      -- discovery.discover() summary
    error        TEXT NOT NULL DEFAULT ''
);
INSERT INTO net_discovery_state (id) VALUES (1) ON CONFLICT DO NOTHING;
