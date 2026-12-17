"""Persistent PostgreSQL index for the deployed CR8 DIG API."""
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from src.acoustic_index import (
    SCHEMA_VERSION, IndexVersionError, MIN_VOTES, MIN_DISTINCT_HASHES,
    MAX_OCCURRENCES, score_fingerprints,
)

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "001_cloud_index.sql"


@contextmanager
def connection(url):
    # prepare_threshold=None is also compatible with transaction poolers.
    with psycopg.connect(url, connect_timeout=5, prepare_threshold=None,
                         row_factory=dict_row) as db:
        db.execute("SET LOCAL statement_timeout = '5s'")
        yield db


def check_schema(db):
    row = db.execute("SELECT version FROM cr8dig.schema_version WHERE singleton").fetchone()
    if not row or row["version"] != SCHEMA_VERSION:
        raise IndexVersionError("Cloud index schema version is incompatible.")


def initialise(url):
    with connection(url) as db:
        db.execute(MIGRATION.read_text(encoding="utf-8"), prepare=False)
        check_schema(db)


def count_recordings(url):
    with connection(url) as db:
        check_schema(db)
        return db.execute("SELECT count(*) AS total FROM cr8dig.recordings").fetchone()["total"]


def register_recording(url, recording_id, title, artist, fingerprints, musicbrainz_id=None):
    if not all(isinstance(value, str) and value.strip() for value in (recording_id, title, artist)):
        raise ValueError("Recording ID, title and artist are required.")
    if musicbrainz_id:
        musicbrainz_id = str(UUID(musicbrainz_id))
    unique = set(fingerprints)
    if len(unique) < MIN_VOTES or len({fingerprint for fingerprint, _ in unique}) < MIN_DISTINCT_HASHES:
        raise ValueError("Not enough distinct landmarks to index this recording.")
    with connection(url) as db:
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
    """Reserve one request atomically in a one-minute window, database time."""
    with connection(url) as db:
        # Delete only superseded buckets; do not store personal identifiers.
        db.execute("DELETE FROM cr8dig.request_budget WHERE bucket < "
                   "floor(extract(epoch FROM now()) / 60)::bigint - 2")
        row = db.execute(
            "INSERT INTO cr8dig.request_budget(scope, bucket, used) "
            "VALUES (%s, floor(extract(epoch FROM now()) / 60)::bigint, 1) "
            "ON CONFLICT(scope, bucket) DO UPDATE SET used=cr8dig.request_budget.used + 1 "
            "WHERE cr8dig.request_budget.used < %s RETURNING used",
            (scope, limit),
        ).fetchone()
        return row is not None
