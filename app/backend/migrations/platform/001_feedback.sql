-- Generation quality: 👎 feedback / failed cases and captured corrections.
-- Replaces eval/failed_cases.yaml. Read by the admin "Generation quality" tab
-- in AI settings (/api/feedback/failed-cases, /api/feedback/corrections).

-- One row per negative / corrected answer. `doc` is the record as the API
-- returns it (question, generated query, comment, suggestion, prompt version…);
-- the columns beside it exist to sort and filter.
CREATE TABLE IF NOT EXISTS rst_failed_cases (
    id       BIGSERIAL PRIMARY KEY,
    ts       TIMESTAMPTZ NOT NULL DEFAULT now(),
    owner    TEXT,
    signal   TEXT,
    question TEXT,
    doc      JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS rst_failed_cases_ts ON rst_failed_cases (ts DESC);

-- One row per correction the distiller looked at, kept or not, so an admin can
-- see what the knowledge base learned and what it threw away.
-- outcome: captured | rejected | duplicate | failed
CREATE TABLE IF NOT EXISTS rst_corrections (
    id         BIGSERIAL PRIMARY KEY,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    owner      TEXT,
    outcome    TEXT NOT NULL,
    correction TEXT NOT NULL,
    question   TEXT,
    title      TEXT,
    content    TEXT,
    kb_doc_id  TEXT
);
CREATE INDEX IF NOT EXISTS rst_corrections_ts ON rst_corrections (ts DESC);
