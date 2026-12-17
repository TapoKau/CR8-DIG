"""Persistent PostgreSQL index for the deployed CR8 DIG API."""
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from src.acoustic_index import (
    IndexVersionError, MIN_VOTES, MIN_DISTINCT_HASHES,
    MAX_OCCURRENCES, score_fingerprints,
)

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
CLOUD_SCHEMA_VERSION = 2


@contextmanager
def connection(url, *, admin=False):
    # prepare_threshold=None is also compatible with transaction poolers.
    with psycopg.connect(url, connect_timeout=5, prepare_threshold=None,
                         row_factory=dict_row) as db:
        db.execute("SET LOCAL statement_timeout = '5s'" if not admin else
                   "SET LOCAL statement_timeout = '60s'")
        yield db


def check_schema(db):
    row = db.execute("SELECT version FROM cr8dig.schema_version WHERE singleton").fetchone()
    if not row or row["version"] != CLOUD_SCHEMA_VERSION:
        raise IndexVersionError("Cloud index schema version is incompatible.")


def check_runtime_role(db):
    """Fail closed if the API was accidentally configured with an owner DSN."""
    row = db.execute("""
        SELECT pg_has_role(current_user, 'cr8dig_api', 'USAGE') AS member,
               NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb) AS limited,
               NOT has_schema_privilege(current_user, 'cr8dig', 'CREATE') AS no_ddl,
               NOT has_table_privilege(current_user, 'cr8dig.recordings',
                   'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS readonly_recordings,
               NOT has_table_privilege(current_user, 'cr8dig.fingerprints',
                   'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS readonly_fingerprints,
               NOT has_table_privilege(current_user, 'cr8dig.schema_version',
                   'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS readonly_version,
               NOT has_table_privilege(current_user, 'cr8dig.request_budget',
                   'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS private_budget
        FROM pg_catalog.pg_roles r WHERE r.rolname = current_user
    """).fetchone()
    if not row or not all(row.values()):
        raise IndexVersionError("Database runtime role is not restricted.")


def initialise(url):
    # Apply both migrations in a single transaction; do not silently downgrade a
    # database created by a newer release. Local SQLite has its own version.
    with connection(url, admin=True) as db:
        db.execute((MIGRATIONS / "001_cloud_index.sql").read_text(encoding="utf-8"), prepare=False)
        row = db.execute("SELECT version FROM cr8dig.schema_version WHERE singleton").fetchone()
        if not row or row["version"] not in (1, CLOUD_SCHEMA_VERSION):
            raise IndexVersionError("Cloud index schema version is incompatible.")
        db.execute((MIGRATIONS / "002_runtime_role.sql").read_text(encoding="utf-8"), prepare=False)
        check_schema(db)


def count_recordings(url, *, admin=False):
    with connection(url, admin=admin) as db:
        check_schema(db)
        if not admin:
            check_runtime_role(db)
        return db.execute("SELECT count(*) AS total FROM cr8dig.recordings").fetchone()["total"]


def register_recording(url, recording_id, title, artist, fingerprints, musicbrainz_id=None):
    if not all(isinstance(value, str) and value.strip() for value in (recording_id, title, artist)):
        raise ValueError("Recording ID, title and artist are required.")
    if musicbrainz_id:
        musicbrainz_id = str(UUID(musicbrainz_id))
    unique = set(fingerprints)
    if len(unique) < MIN_VOTES or len({fingerprint for fingerprint, _ in unique}) < MIN_DISTINCT_HASHES:
        raise ValueError("Not enough distinct landmarks to index this recording.")
    with connection(url, admin=True) as db:
        check_schema(db)
        db.execute(
            "INSERT INTO cr8dig.recordings VALUES (%s, %s, %s, %s) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title, "
            "artist=excluded.artist, musicbrainz_id=excluded.musicbrainz_id",
            (recording_id, title, artist, musicbrainz_id),
        )
        db.execute("DELETE FROM cr8dig.fingerprints WHERE recording_id=%s", (recording_id,))
        with db.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO cr8dig.fingerprints VALUES (%s, %s, %s)",
                [(recording_id, fingerprint, int(frame)) for fingerprint, frame in unique],
            )
    return len(unique)


def recognise(url, query_fingerprints):
    with connection(url) as db:
        # A consistent snapshot if an administrator replaces a recording.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        check_schema(db)
        check_runtime_role(db)
        total = db.execute("SELECT count(*) AS total FROM cr8dig.recordings").fetchone()["total"]

        def fetch_rows(chunk):
            return db.execute(
                "SELECT hash, recording_id, frame FROM cr8dig.fingerprints "
                "WHERE hash = ANY(%s) AND hash IN (SELECT hash FROM cr8dig.fingerprints "
                "WHERE hash = ANY(%s) GROUP BY hash HAVING count(*) <= %s)",
                (chunk, chunk, MAX_OCCURRENCES),
            )

        def get_recording(recording_id):
            return db.execute("SELECT * FROM cr8dig.recordings WHERE id=%s",
                              (recording_id,)).fetchone()

        return score_fingerprints(query_fingerprints, total, fetch_rows, get_recording)


def take_budget(url, scope, limit):
    """Call the only privileged write capability exposed to the runtime role."""
    with connection(url) as db:
        check_schema(db)
        check_runtime_role(db)
        row = db.execute("SELECT cr8dig.reserve_request(%s, %s) AS allowed",
                         (scope, limit)).fetchone()
        return bool(row and row["allowed"])
