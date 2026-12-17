"""Persistent local fingerprint index and offset voting (no trained model yet)."""
from collections import defaultdict
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from uuid import UUID

from src.acoustic_features import HOP_LENGTH, SAMPLE_RATE

DEFAULT_INDEX = Path(__file__).resolve().parents[1] / ".cr8dig" / "fingerprints.sqlite3"
SCHEMA_VERSION = 1
MIN_VOTES = 15
MIN_DISTINCT_HASHES = 8
MIN_QUERY_COVERAGE = 0.08
AMBIGUITY_RATIO = 0.8
MAX_OCCURRENCES = 500
MAX_MATCH_EVENTS = 250000


class IndexVersionError(ValueError):
    """The on-disk schema is not compatible with this engine."""


def index_path():
    return Path(os.environ.get("CR8_DIG_INDEX", DEFAULT_INDEX))


def connect(path):
    db = sqlite3.connect(str(path), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialise(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db, db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SCHEMA_VERSION):
            raise IndexVersionError("Index version is incompatible. Rebuild the reference index.")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS recordings (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
                musicbrainz_id TEXT
            );
            CREATE TABLE IF NOT EXISTS fingerprints (
                recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
                hash TEXT NOT NULL, frame INTEGER NOT NULL,
                PRIMARY KEY (recording_id, hash, frame)
            );
            CREATE INDEX IF NOT EXISTS fingerprint_hash ON fingerprints(hash);
            PRAGMA user_version = 1;
        """)


def register_recording(path, recording_id, title, artist, fingerprints, musicbrainz_id=None):
    if not all(isinstance(value, str) and value.strip() for value in (recording_id, title, artist)):
        raise ValueError("Recording ID, title and artist are required.")
    if musicbrainz_id:
        musicbrainz_id = str(UUID(musicbrainz_id))
    unique = set(fingerprints)
    if len(unique) < MIN_VOTES or len({fingerprint for fingerprint, _ in unique}) < MIN_DISTINCT_HASHES:
        raise ValueError("Not enough distinct landmarks to index this recording.")
    initialise(path)
    with closing(connect(path)) as db, db:
        db.execute("INSERT INTO recordings VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                   "title=excluded.title, artist=excluded.artist, musicbrainz_id=excluded.musicbrainz_id",
                   (recording_id, title, artist, musicbrainz_id))
        db.execute("DELETE FROM fingerprints WHERE recording_id = ?", (recording_id,))
        db.executemany("INSERT INTO fingerprints VALUES (?, ?, ?)",
                       ((recording_id, fingerprint, int(frame)) for fingerprint, frame in unique))
    return len(unique)


def count_recordings(path):
    if not Path(path).is_file():
        return 0
    with closing(connect(path)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise IndexVersionError("Index version is incompatible. Rebuild the reference index.")
        return db.execute("SELECT count(*) FROM recordings").fetchone()[0]


def score_fingerprints(query_fingerprints, total, fetch_rows, get_recording):
    """Shared offset-voting algorithm, independent of the database backend."""
    query = set(query_fingerprints)
    result = {"status": "empty_index" if not total else "no_match",
              "indexed_recordings": total, "query_fingerprints": len(query), "matches": []}
    if not total or not query:
        return result
    query_times = defaultdict(list)
    for fingerprint, frame in query:
        query_times[fingerprint].append(frame)

    evidence = defaultdict(set)
    events = 0
    hashes = sorted(query_times)
    for start in range(0, len(hashes), 300):
        for row in fetch_rows(hashes[start:start + 300]):
            for frame in query_times[row["hash"]]:
                offset = row["frame"] - frame
                evidence[(row["recording_id"], offset)].add((row["hash"], frame))
                events += 1
                if events > MAX_MATCH_EVENTS:
                    result["status"] = "too_many_matches"
                    return result

    # Allow one frame of timing jitter; never double count a query landmark.
    best = {}
    for (recording_id, offset), points in evidence.items():
        nearby = points | evidence.get((recording_id, offset - 1), set()) | evidence.get(
            (recording_id, offset + 1), set())
        count = len(nearby)
        distinct = len({fingerprint for fingerprint, _ in nearby})
        coverage = count / len(query)
        if count < MIN_VOTES or distinct < MIN_DISTINCT_HASHES or coverage < MIN_QUERY_COVERAGE:
            continue
        rank = (count, distinct, len(points), -abs(offset), -offset)
        if recording_id not in best or rank > best[recording_id][0]:
            best[recording_id] = (rank, offset, coverage)

    for recording_id, (rank, offset, coverage) in sorted(
        best.items(), key=lambda item: (-item[1][0][0], -item[1][0][1], item[0])
    )[:5]:
        recording = get_recording(recording_id)
        if recording is None:
            continue
        result["matches"].append({
            **dict(recording),
            "matching_fingerprints": rank[0],
            "distinct_hashes": rank[1],
            "query_coverage": round(coverage, 3),
            "offset_seconds": round(offset * HOP_LENGTH / SAMPLE_RATE, 2),
        })
    matches = result["matches"]
    if matches:
        ambiguous = (len(matches) > 1 and matches[1]["matching_fingerprints"] >=
                     AMBIGUITY_RATIO * matches[0]["matching_fingerprints"])
        result["status"] = "ambiguous" if ambiguous else "match"
    return result


def recognise(path, query_fingerprints):
    total = count_recordings(path)
    if not total:
        return score_fingerprints(query_fingerprints, 0, None, None)
    with closing(connect(path)) as db:
        def fetch_rows(chunk):
            placeholders = ",".join("?" for _ in chunk)
            return db.execute(
                f"SELECT hash, recording_id, frame FROM fingerprints WHERE hash IN ({placeholders}) "
                f"AND hash IN (SELECT hash FROM fingerprints WHERE hash IN ({placeholders}) "
                "GROUP BY hash HAVING COUNT(*) <= ?)",
                (*chunk, *chunk, MAX_OCCURRENCES),
            )
        def get_recording(recording_id):
            return db.execute("SELECT * FROM recordings WHERE id = ?", (recording_id,)).fetchone()
        return score_fingerprints(query_fingerprints, total, fetch_rows, get_recording)
