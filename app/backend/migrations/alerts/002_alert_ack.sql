-- MTTA: when a person first acted on an alert (a disposition on the alerts or
-- triage page, or an escalation). MTTR uses resolved_at from 001.
ALTER TABLE rst_alerts ADD COLUMN IF NOT EXISTS acked_at TIMESTAMPTZ;
ALTER TABLE rst_alerts ADD COLUMN IF NOT EXISTS acked_by TEXT;
