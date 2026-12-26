-- Network device inventory (decision 2a), interface policy (D1), HA flag (D6),
-- model -> firewall session capacity (D2).

CREATE TABLE IF NOT EXISTS net_devices (
    instance       TEXT PRIMARY KEY,          -- = Prometheus `instance` label (device name)
    hostname       TEXT NOT NULL DEFAULT '',  -- sysName
    mgmt_ip        TEXT NOT NULL DEFAULT '',
    vendor         TEXT NOT NULL DEFAULT '',  -- vendors.yaml id
    model          TEXT NOT NULL DEFAULT '',
    role           TEXT NOT NULL DEFAULT '',  -- core/aggregation/access/border/firewall
    site           TEXT NOT NULL DEFAULT '',
    rack           TEXT NOT NULL DEFAULT '',
    owner          TEXT NOT NULL DEFAULT '',
    sys_object_id  TEXT NOT NULL DEFAULT '',
    sys_descr      TEXT NOT NULL DEFAULT '',
    ha_configured  BOOLEAN NOT NULL DEFAULT FALSE,
    monitored      BOOLEAN NOT NULL DEFAULT TRUE,  -- expected to be collected
    source         TEXT NOT NULL DEFAULT 'manual', -- discovered / csv / manual
    -- Fields set by hand or CSV; discovery never overwrites them.
    pinned         TEXT[] NOT NULL DEFAULT '{}',
    last_seen      TIMESTAMPTZ,                    -- last discovery that saw it in Prometheus
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS net_interfaces (
    instance      TEXT NOT NULL REFERENCES net_devices(instance) ON DELETE CASCADE,
    if_index      TEXT NOT NULL,               -- string, same as the IF-MIB label
    if_name       TEXT NOT NULL DEFAULT '',
    if_alias      TEXT NOT NULL DEFAULT '',
    speed_mbps    DOUBLE PRECISION,
    admin_status  SMALLINT,
    oper_status   SMALLINT,
    policy        TEXT NOT NULL DEFAULT 'default'
                  CHECK (policy IN ('default', 'critical', 'ignore')),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (instance, if_index)
);

CREATE TABLE IF NOT EXISTS net_session_capacity (
    model         TEXT NOT NULL,               -- unique case-insensitively (index below)
    max_sessions  BIGINT NOT NULL CHECK (max_sessions > 0),
    builtin       BOOLEAN NOT NULL DEFAULT FALSE,  -- shipped preset, not entered by the customer
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS net_session_capacity_model_ci ON net_session_capacity (lower(model));

-- Presets: vendor datasheet "max concurrent sessions" for common models.
-- Reference values; the UI marks them as presets and the customer can override.
INSERT INTO net_session_capacity (model, max_sessions, builtin) VALUES
    ('USG6650E',            12000000, TRUE),
    ('USG6620E',             6000000, TRUE),
    ('ASA5525-X',             500000, TRUE),
    ('ASA5545-X',            1000000, TRUE),
    ('ASA5555-X',            1000000, TRUE),
    ('SRX300',                 64000, TRUE),
    ('SRX345',                375000, TRUE),
    ('SRX1500',              2000000, TRUE),
    ('SRX4100',              5000000, TRUE),
    ('FortiGate-100F',       1500000, TRUE),
    ('FortiGate-200F',       3000000, TRUE),
    ('FortiGate-600F',       8000000, TRUE),
    ('FortiGate-1800F',     12000000, TRUE),
    ('PA-220',                 64000, TRUE),
    ('PA-850',                192000, TRUE),
    ('PA-3220',              3000000, TRUE),
    ('PA-5220',              4000000, TRUE),
    ('SecPath F1000-AI-55',  6000000, TRUE),
    ('SG-6000-E3960',        3000000, TRUE),
    ('AF-1000-B1350',        2000000, TRUE),
    ('Check Point 6600',     8000000, TRUE)
ON CONFLICT DO NOTHING;
