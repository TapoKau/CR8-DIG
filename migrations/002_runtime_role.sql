-- Separate the runtime service's privileges from catalogue administration.
-- Apply as the dedicated database owner. No password or LOGIN is created here.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'cr8dig_api') THEN
        CREATE ROLE cr8dig_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'cr8dig_api'
               AND (rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls)) THEN
        RAISE EXCEPTION 'Existing cr8dig_api role is not a safe group role';
    END IF;
END $$;

REVOKE ALL ON SCHEMA cr8dig FROM cr8dig_api;
REVOKE ALL ON ALL TABLES IN SCHEMA cr8dig FROM cr8dig_api;
GRANT USAGE ON SCHEMA cr8dig TO cr8dig_api;
GRANT SELECT ON cr8dig.schema_version, cr8dig.recordings, cr8dig.fingerprints TO cr8dig_api;

-- RLS policies allow read-only inference. These do not grant catalogue writes.
DROP POLICY IF EXISTS runtime_version ON cr8dig.schema_version;
CREATE POLICY runtime_version ON cr8dig.schema_version FOR SELECT TO cr8dig_api USING (true);
DROP POLICY IF EXISTS runtime_recordings ON cr8dig.recordings;
CREATE POLICY runtime_recordings ON cr8dig.recordings FOR SELECT TO cr8dig_api USING (true);
DROP POLICY IF EXISTS runtime_fingerprints ON cr8dig.fingerprints;
CREATE POLICY runtime_fingerprints ON cr8dig.fingerprints FOR SELECT TO cr8dig_api USING (true);

-- The sole runtime write capability is a narrowly scoped atomic budget operation.
-- SECURITY DEFINER is deliberate: the caller has no direct budget table access.
-- Fixed search_path and qualified table names avoid object shadowing.
CREATE OR REPLACE FUNCTION cr8dig.reserve_request(p_scope text, p_limit integer)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    reserved integer;
    current_bucket bigint := floor(extract(epoch FROM statement_timestamp()) / 60)::bigint;
BEGIN
    IF p_scope IS NULL OR p_scope NOT IN ('recognition', 'metadata', 'diagnostics')
       OR p_limit IS NULL OR p_limit < 1 OR p_limit > 300 THEN
        RAISE EXCEPTION 'Invalid request budget' USING ERRCODE = '22023';
    END IF;
    DELETE FROM cr8dig.request_budget WHERE bucket < current_bucket - 2;
    INSERT INTO cr8dig.request_budget(scope, bucket, used)
    VALUES (p_scope, current_bucket, 1)
    ON CONFLICT(scope, bucket) DO UPDATE SET used = cr8dig.request_budget.used + 1
    WHERE cr8dig.request_budget.used < p_limit
    RETURNING used INTO reserved;
    RETURN reserved IS NOT NULL;
END;
$$;
REVOKE ALL ON FUNCTION cr8dig.reserve_request(text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cr8dig.reserve_request(text, integer) TO cr8dig_api;

UPDATE cr8dig.schema_version SET version=2 WHERE singleton AND version=1;
