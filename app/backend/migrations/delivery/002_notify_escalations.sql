-- notify/config.py — targets gain `escalations` (receive escalated triage
-- clusters; default on). Code already reads a missing key as on; this makes the
-- stored documents say so explicitly. Version bump: an editor holding the old
-- version re-reads instead of writing over the backfill.
UPDATE rst_notify_config
SET doc = jsonb_set(doc, '{targets}', (
        SELECT coalesce(jsonb_agg(CASE WHEN t ? 'escalations' THEN t
                                       ELSE t || '{"escalations": true}'::jsonb END), '[]'::jsonb)
        FROM jsonb_array_elements(doc -> 'targets') AS t)),
    version = version + 1,
    updated_at = now()
WHERE jsonb_typeof(doc -> 'targets') = 'array'
  AND EXISTS (SELECT 1 FROM jsonb_array_elements(doc -> 'targets') AS t WHERE NOT t ? 'escalations');
