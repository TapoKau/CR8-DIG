-- OPTIONAL owner-reviewed historical capture, NOT a migration or startup seed.
-- Source: user's successful MusicBrainz CLI results on 2026-12-17 (date only).
-- Focal search and both relationship IDs/titles/artists/durations were supplied
-- in the project conversation. The oldest instant on that date is conservative.
-- No audio, lyrics, artwork, invented edges, or raw search query is included.
-- Do not run without explicit owner approval; a current approved live lookup
-- via src.metadata_admin is preferable. This will naturally expire after 30 days.
BEGIN;
SELECT pg_advisory_xact_lock(738164, 3);
INSERT INTO cr8dig_metadata.snapshots(recording_id, fetched_at, payload)
SELECT '567671b0-53f8-4314-91bc-fae87cd0197b'::uuid, '2026-12-17 00:00:00+00'::timestamptz,
       '{
         "recording":{"id":"567671b0-53f8-4314-91bc-fae87cd0197b","title":"Time: The Donut of the Heart","artist":"J Dilla","duration":98.72,"release_date":"2006-02-07","release_id":null},
         "samples_from":[{"id":"699ee332-9761-457e-b5b1-3308102d7ec6","title":"All I Do Is Think of You","artist":"The Jackson 5","duration":193.666,"release_date":null,"release_id":null}],
         "sampled_by":[{"id":"883fc38e-8472-49af-84b1-6f706b665199","title":"Where to Now","artist":"Drake","duration":114.0,"release_date":null,"release_id":null}]
       }'::jsonb
WHERE statement_timestamp() <= '2026-12-17 00:00:00+00'::timestamptz + interval '30 days'
  AND (SELECT count(*) FROM cr8dig_metadata.snapshots) < 200
ON CONFLICT (recording_id) DO NOTHING;
COMMIT;
