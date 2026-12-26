-- Model-call usage per UTC day, provider and model: the cost statistics in
-- AI settings. One upserted row per (day, provider, model), not per call.
CREATE TABLE IF NOT EXISTS rst_llm_usage (
    day               DATE   NOT NULL,
    provider          TEXT   NOT NULL,
    model             TEXT   NOT NULL,
    calls             BIGINT NOT NULL DEFAULT 0,
    prompt_tokens     BIGINT NOT NULL DEFAULT 0,
    completion_tokens BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (day, provider, model)
);
