-- EULA click-through (EULA preamble "How you accept"): one row per identity and
-- EULA version. Kept as evidence of acceptance; never updated or pruned.
-- identity: password account name, "<source>:<name>" for SSO / proxy-header
-- users, or "@installation" when an admin accepts for an install without
-- per-user identity.
CREATE TABLE IF NOT EXISTS rst_eula_acceptances (
    identity    TEXT        NOT NULL,
    version     TEXT        NOT NULL,
    accepted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip          TEXT        NOT NULL DEFAULT '',
    user_agent  TEXT        NOT NULL DEFAULT '',
    PRIMARY KEY (identity, version)
);
