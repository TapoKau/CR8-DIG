-- Optional, independent metadata cache. Apply as the database owner only
-- after approval. Does not change acoustic schema version, fingerprints,
-- request budgets or the Supabase public/Data API schema.
CREATE SCHEMA IF NOT EXISTS cr8dig_metadata;
REVOKE ALL ON SCHEMA cr8dig_metadata FROM PUBLIC, cr8dig_api;
GRANT USAGE ON SCHEMA cr8dig_metadata TO cr8dig_api;

CREATE TABLE IF NOT EXISTS cr8dig_metadata.snapshots (
    recording_id uuid PRIMARY KEY,
    fetched_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    payload jsonb NOT NULL,
    CHECK (octet_length(payload::text) <= 65536),
    CHECK (jsonb_typeof(payload) = 'object'),
    CHECK (payload->'recording'->>'id' = recording_id::text)
);
ALTER TABLE cr8dig_metadata.snapshots ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON cr8dig_metadata.snapshots FROM PUBLIC, cr8dig_api;
GRANT SELECT ON cr8dig_metadata.snapshots TO cr8dig_api;
DROP POLICY IF EXISTS runtime_metadata_read ON cr8dig_metadata.snapshots;
CREATE POLICY runtime_metadata_read ON cr8dig_metadata.snapshots
    FOR SELECT TO cr8dig_api USING (true);

-- Runtime cannot insert/update/delete rows directly. This capability accepts
-- only bounded metadata snapshots, never SQL, user queries or audio.
CREATE OR REPLACE FUNCTION cr8dig_metadata.store_snapshot(p_id uuid, p_payload jsonb)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    item jsonb;
BEGIN
    IF p_id IS NULL OR p_payload IS NULL OR octet_length(p_payload::text) > 65536
       OR jsonb_typeof(p_payload) IS DISTINCT FROM 'object'
       OR jsonb_typeof(p_payload->'recording') IS DISTINCT FROM 'object'
       OR p_payload->'recording'->>'id' IS DISTINCT FROM p_id::text
       OR jsonb_typeof(p_payload->'samples_from') IS DISTINCT FROM 'array'
       OR jsonb_typeof(p_payload->'sampled_by') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'Invalid metadata snapshot' USING ERRCODE = '22023';
    END IF;
    IF (p_payload - ARRAY['recording','samples_from','sampled_by']) <> '{}'::jsonb
       OR jsonb_array_length(p_payload->'samples_from') + jsonb_array_length(p_payload->'sampled_by') > 100 THEN
        RAISE EXCEPTION 'Metadata snapshot exceeds limits' USING ERRCODE = '22023';
    END IF;
    -- JSON operators and || have equal precedence; bracket each extraction.
    FOR item IN SELECT value FROM jsonb_array_elements(
        jsonb_build_array(p_payload->'recording') || (p_payload->'samples_from') || (p_payload->'sampled_by'))
    LOOP
        IF jsonb_typeof(item) IS DISTINCT FROM 'object'
           OR COALESCE(item->>'id','') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
           OR jsonb_typeof(item->'title') IS DISTINCT FROM 'string'
           OR jsonb_typeof(item->'artist') IS DISTINCT FROM 'string'
           OR length(item->>'title') NOT BETWEEN 1 AND 512
           OR length(item->>'artist') NOT BETWEEN 1 AND 512
           OR (item ? 'duration' AND jsonb_typeof(item->'duration') NOT IN ('number', 'null'))
           OR (item ? 'release_date' AND jsonb_typeof(item->'release_date') NOT IN ('string', 'null'))
           OR length(item->>'release_date') > 10
           OR (item->>'release_id' IS NOT NULL AND item->>'release_id' !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
           OR (item - ARRAY['id','title','artist','duration','release_date','release_id']) <> '{}'::jsonb THEN
            RAISE EXCEPTION 'Invalid metadata track' USING ERRCODE = '22023';
        END IF;
    END LOOP;

    -- Serialize the small eviction critical section across API instances.
    -- Without this lock concurrent writers could exceed the catalogue cap.
    PERFORM pg_advisory_xact_lock(738164, 3);
    DELETE FROM cr8dig_metadata.snapshots
      WHERE fetched_at < statement_timestamp() - interval '30 days';
    INSERT INTO cr8dig_metadata.snapshots(recording_id, payload)
      VALUES (p_id, p_payload)
      ON CONFLICT (recording_id) DO UPDATE SET
        payload = excluded.payload, fetched_at = excluded.fetched_at
      WHERE cr8dig_metadata.snapshots.payload IS DISTINCT FROM excluded.payload
        OR cr8dig_metadata.snapshots.fetched_at < statement_timestamp() - interval '5 minutes';
    DELETE FROM cr8dig_metadata.snapshots WHERE recording_id IN (
        SELECT recording_id FROM cr8dig_metadata.snapshots
        ORDER BY fetched_at DESC, recording_id OFFSET 200
    );
END;
$$;
REVOKE ALL ON FUNCTION cr8dig_metadata.store_snapshot(uuid, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cr8dig_metadata.store_snapshot(uuid, jsonb) TO cr8dig_api;

-- These Data API roles are not present on vanilla PostgreSQL CI. Revoke any
-- project-specific default privileges if present on hosted Supabase.
DO $$
DECLARE role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated', 'service_role']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = role_name) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA cr8dig_metadata FROM %I', role_name);
            EXECUTE format('REVOKE ALL ON cr8dig_metadata.snapshots FROM %I', role_name);
            EXECUTE format('REVOKE ALL ON FUNCTION cr8dig_metadata.store_snapshot(uuid, jsonb) FROM %I', role_name);
        END IF;
    END LOOP;
END;
$$;
