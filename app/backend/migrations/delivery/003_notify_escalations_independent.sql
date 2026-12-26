-- D32: "receive escalations" no longer depends on "subscribe to AI findings";
-- each switch decides on its own. Until now a target with findings off never
-- got escalations whatever its `escalations` flag said, so turn that flag off
-- on those targets: nobody starts receiving pushes they did not get before.
-- Version bump: an editor holding the old version re-reads first.
UPDATE rst_notify_config
SET doc = jsonb_set(doc, '{targets}', (
        SELECT coalesce(jsonb_agg(CASE WHEN coalesce((t ->> 'findings')::boolean, false) THEN t
                                       ELSE t || '{"escalations": false}'::jsonb END), '[]'::jsonb)
        FROM jsonb_array_elements(doc -> 'targets') AS t)),
    version = version + 1,
    updated_at = now()
WHERE jsonb_typeof(doc -> 'targets') = 'array'
  AND EXISTS (SELECT 1 FROM jsonb_array_elements(doc -> 'targets') AS t
              WHERE NOT coalesce((t ->> 'findings')::boolean, false)
                AND coalesce((t ->> 'escalations')::boolean, true));
