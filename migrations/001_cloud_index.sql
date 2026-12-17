-- Private schema. Run as the dedicated project's database owner, never from
-- the browser. The local SQLite schema is not changed.
CREATE SCHEMA IF NOT EXISTS cr8dig;
REVOKE ALL ON SCHEMA cr8dig FROM PUBLIC;

CREATE TABLE IF NOT EXISTS cr8dig.schema_version (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    version INTEGER NOT NULL CHECK (version > 0)
);
INSERT INTO cr8dig.schema_version(singleton, version)
VALUES (TRUE, 1) ON CONFLICT (singleton) DO NOTHING;

CREATE TABLE IF NOT EXISTS cr8dig.recordings (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    musicbrainz_id TEXT
);
CREATE TABLE IF NOT EXISTS cr8dig.fingerprints (
    recording_id TEXT NOT NULL REFERENCES cr8dig.recordings(id) ON DELETE CASCADE,
    hash TEXT NOT NULL CHECK (length(hash) = 64),
    frame INTEGER NOT NULL CHECK (frame >= 0),
    PRIMARY KEY (recording_id, hash, frame)
);
CREATE INDEX IF NOT EXISTS cr8dig_fingerprint_hash ON cr8dig.fingerprints(hash);

-- Atomic global budget shared by instances. No raw audio or IP address stored.
CREATE TABLE IF NOT EXISTS cr8dig.request_budget (
    scope TEXT NOT NULL,
    bucket BIGINT NOT NULL,
    used INTEGER NOT NULL CHECK (used > 0),
    PRIMARY KEY (scope, bucket)
);
REVOKE ALL ON ALL TABLES IN SCHEMA cr8dig FROM PUBLIC;
ALTER TABLE cr8dig.schema_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE cr8dig.recordings ENABLE ROW LEVEL SECURITY;
ALTER TABLE cr8dig.fingerprints ENABLE ROW LEVEL SECURITY;
ALTER TABLE cr8dig.request_budget ENABLE ROW LEVEL SECURITY;
