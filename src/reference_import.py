"""Administrator-only, permission-aware reference preparation and append.

This tool never downloads music. An operator supplies WAVs they may index and
records a private provenance note. The note is an attestation, not proof of
permission. Prepared bundles contain fingerprints, chroma and metadata only.
"""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re
import sqlite3

from src.acoustic_features import read_pcm_wav, fingerprint_audio, MAX_REFERENCE_SECONDS
from src.acoustic_index import (initialise, connect, SCHEMA_VERSION, MIN_VOTES,
                                MIN_DISTINCT_HASHES)
from src.metric_features import robust_chroma
from src.metric_runtime import (MODEL_ID, MAX_REFS, MAX_REFERENCE_SECONDS as METRIC_SECONDS,
                                MAX_CATALOG_BYTES, load_catalogue)
from src.ml_runtime import read_json, metadata, label

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_BATCH = 32
MAX_HASHES = 250_000
MAX_BUNDLE_BYTES = 30 * 1024 * 1024
RIGHTS = ("original", "licensed", "public_domain", "permission")
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")
HASH_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


def permission(entry):
    rights = entry.get("rights")
    if not isinstance(rights, dict) or rights.get("basis") not in RIGHTS or rights.get("indexing_authorized") is not True:
        raise ValueError("Each reference requires explicit indexing permission and a rights basis.")
    # Keep proof/evidence local; don't require a sensitive contract to be uploaded.
    note = rights.get("evidence")
    if not isinstance(note, str) or not 1 <= len(note.strip()) <= 1000 or any(ord(c) < 32 for c in note):
        raise ValueError("Each reference requires a short private provenance note.")
    return {"basis": rights["basis"], "indexing_authorized": True, "evidence": note.strip()}


def identity(entry):
    id_, title, artist, mbid = metadata(entry)
    if not ID_PATTERN.fullmatch(id_) or any(ord(c) < 32 for c in title+artist):
        raise ValueError("Use a safe recording ID and plain-text title/artist.")
    return id_, title, artist, mbid


def prepare(manifest_path, output):
    """Validate all inputs, then publish an immutable local batch directory."""
    manifest_path, output = Path(manifest_path).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new empty destination; existing bundles are never replaced.")
    data = read_json(manifest_path, 128 * 1024)
    entries = data.get("references") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_BATCH:
        raise ValueError("Prepare 1–32 authorized WAV files at a time.")
    name = label(data.get("label"))
    records, feature_entries, ids, digests = [], [], set(), set()
    total = 0
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Expected a reference object.")
        id_, title, artist, mbid = identity(entry)
        rights = permission(entry)
        file = entry.get("file")
        if not isinstance(file, str) or not file:
            raise ValueError("Use a relative WAV path inside the manifest directory.")
        relative = Path(file)
        path = (manifest_path.parent / relative).resolve()
        if (relative.is_absolute() or not path.is_relative_to(manifest_path.parent)
                or not path.is_file() or path.suffix.lower() != ".wav"):
            raise ValueError("Use a relative WAV path inside the manifest directory.")
        if id_ in ids:
            raise ValueError("Duplicate reference ID in batch.")
        # Hash and decode exactly the same bounded bytes (not separate file reads).
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES+1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("Reference WAV exceeds 64 MB.")
        digest = sha256(raw).hexdigest()
        if digest in digests:
            raise ValueError("Duplicate WAV in batch.")
        audio, rate = read_pcm_wav(raw, MAX_REFERENCE_SECONDS)
        offset = entry.get("metric_start_seconds", 0)
        if type(offset) is not int or not 0 <= offset*rate <= len(audio)-3*rate:
            raise ValueError("Metric excerpt start must leave at least three seconds.")
        segment = audio[offset*rate:(offset+METRIC_SECONDS)*rate]
        frames = robust_chroma(segment, rate)
        hashes = sorted(set(fingerprint_audio(audio, rate)))
        if len(hashes) < MIN_VOTES or len({x for x,_ in hashes}) < MIN_DISTINCT_HASHES or not frames.any():
            raise ValueError("Reference lacks sufficient distinct acoustic evidence.")
        total += len(hashes)
        if total > MAX_HASHES:
            raise ValueError("Batch fingerprint count exceeds 250,000.")
        common = {"id": id_, "title": title, "artist": artist, "musicbrainz_id": mbid}
        records.append({**common, "source_sha256": digest, "rights": rights,
                        "duration_seconds": round(len(audio)/rate, 3), "fingerprints": hashes})
        feature_entries.append({**common, "source_sha256": digest, "metric_start_seconds": offset,
                                "chroma": frames.tolist()})
        ids.add(id_)
        digests.add(digest)
    # No raw audio or filenames are copied into either output. The private
    # bundle records authorization; the runtime feature catalogue omits notes.
    bundle = {"schema_version": 1, "label": name, "records": records}
    catalogue = {"schema_version": 1, "model_id": MODEL_ID, "label": name,
                 "references": feature_entries}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".import-") as temporary:
        staged = Path(temporary)/"bundle"
        staged.mkdir(mode=0o700)
        for filename, value in (("batch.json", bundle), ("metric_catalogue.json", catalogue)):
            payload = json.dumps(value, allow_nan=False, separators=(",", ":"))
            if len(payload.encode()) > MAX_BUNDLE_BYTES:
                raise ValueError("Prepared bundle exceeds its size limit.")
            path = staged/filename
            with path.open("x", encoding="utf-8") as stream:
                stream.write(payload+"\n")
            path.chmod(0o600)
        staged.rename(output)
    return {"references": len(records), "fingerprints": total,
            "batch_sha256": sha256((output/"batch.json").read_bytes()).hexdigest()}



def merge_catalogues(inputs, output, name):
    """Combine prepared V2 feature batches without replacing any identity."""
    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new catalogue path.")
    entries, ids, digests = [], set(), set()
    for source in inputs:
        data = read_json(source, MAX_CATALOG_BYTES)
        if data.get("schema_version") != 1 or data.get("model_id") != MODEL_ID:
            raise ValueError("Incompatible metric catalogue.")
        for entry in data["references"]:
            id_, *_ = identity(entry)
            digest = entry.get("source_sha256")
            if id_ in ids or not isinstance(digest, str) or not HASH_PATTERN.fullmatch(digest) or digest in digests:
                raise ValueError("Duplicate or invalid reference identity/digest.")
            entries.append(entry)
            ids.add(id_)
            digests.add(digest)
            if len(entries) > MAX_REFS:
                raise ValueError("Consolidated catalogue exceeds 128 references.")
    if len(entries) < 2:
        raise ValueError("A retrieval catalogue needs at least two references.")
    content = {"schema_version": 1, "model_id": MODEL_ID, "label": label(name), "references": entries}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".merge-") as temporary:
        candidate = Path(temporary)/"catalogue.json"
        candidate.write_text(json.dumps(content, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        candidate.chmod(0o600)
        load_catalogue(candidate)
        # Exclusive create disallows overwriting an unrelated catalogue if
        # another process creates the destination while validation runs.
        with output.open("xb") as stream:
            stream.write(candidate.read_bytes())
    return len(entries)


def reviewed_batch(path, expected_digest):
    """Refuse altered or unreviewed bundles, invalid hashes and duplicate IDs."""
    path = Path(path)
    if not path.is_file() or not HASH_PATTERN.fullmatch(expected_digest):
        raise ValueError("Provide the SHA-256 of the reviewed batch.")
    with path.open("rb") as stream:
        payload = stream.read(MAX_BUNDLE_BYTES+1)
    if len(payload) > MAX_BUNDLE_BYTES or sha256(payload).hexdigest() != expected_digest:
        raise ValueError("Batch digest mismatch or size exceeded; review again.")
    data = json.loads(payload)
    records = data.get("records")
    if data.get("schema_version") != 1 or not isinstance(records, list) or not 1 <= len(records) <= MAX_BATCH:
        raise ValueError("Invalid prepared bundle.")
    ids, digests, total = set(), set(), 0
    for row in records:
        id_, *_ = identity(row)
        permission(row)
        digest = row.get("source_sha256")
        if id_ in ids or not isinstance(digest, str) or not HASH_PATTERN.fullmatch(digest) or digest in digests:
            raise ValueError("Duplicate or invalid identity/digest.")
        hashes = row.get("fingerprints")
        if not isinstance(hashes, list) or not MIN_VOTES <= len(hashes) <= MAX_HASHES:
            raise ValueError("Invalid fingerprint count.")
        for pair in hashes:
            if (not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                    or not HASH_PATTERN.fullmatch(pair[0]) or type(pair[1]) is not int
                    or not 0 <= pair[1] <= 100_000):
                raise ValueError("Invalid fingerprint landmark.")
        if len({tuple(pair) for pair in hashes}) != len(hashes) or len({p[0] for p in hashes}) < MIN_DISTINCT_HASHES:
            raise ValueError("Duplicate or insufficient landmarks.")
        total += len(hashes)
        if total > MAX_HASHES:
            raise ValueError("Batch fingerprint count exceeds 250,000.")
        ids.add(id_)
        digests.add(digest)
    return records



def append_sql(records):
    """Generate one append-only PostgreSQL statement for a reviewed batch.

    Escape backslash and quotes explicitly using E literals independent of
    standard_conforming_strings. This is for the authorized SQL connector or
    a private operator, not request-time execution. No dynamic table names.
    """
    def literal(text):
        return "NULL" if text is None else "E'" + text.replace("\\", "\\\\").replace("'", "''") + "'"
    track_rows, landmark_rows = [], []
    for row in records:
        id_, title, artist, mbid = identity(row)
        track_rows.append("(" + ",".join(map(literal, (id_, title, artist, mbid))) + ")")
        for digest, frame in row["fingerprints"]:
            landmark_rows.append(f"({literal(id_)},{literal(digest)},{int(frame)})")
    return ("WITH added AS (INSERT INTO cr8dig.recordings(id,title,artist,musicbrainz_id) VALUES\n"
            + ",\n".join(track_rows) + "\nRETURNING id),\n"
            "landmarks AS (INSERT INTO cr8dig.fingerprints(recording_id,hash,frame) "
            "SELECT f.id,f.hash,f.frame FROM (VALUES\n" + ",\n".join(landmark_rows)
            + "\n) AS f(id,hash,frame) JOIN added ON added.id=f.id RETURNING recording_id)\n"
            "SELECT recording_id,count(*)::int AS fingerprint_count FROM landmarks GROUP BY recording_id ORDER BY recording_id;\n")


def append_local(path, records):
    """Atomic append; duplicate IDs roll back the entire batch."""
    initialise(path)
    with closing(connect(path)) as db, db:
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Incompatible SQLite index.")
        db.execute("BEGIN IMMEDIATE")
        for row in records:
            id_, title, artist, mbid = identity(row)
            db.execute("INSERT INTO recordings VALUES (?,?,?,?)", (id_, title, artist, mbid))
            db.executemany("INSERT INTO fingerprints VALUES (?,?,?)",
                           ((id_, digest, frame) for digest, frame in row["fingerprints"]))


def append_cloud(url, records, *, test=False):
    """Separate administrator, verified TLS, no overwrite, one transaction."""
    from src.cloud_index import connection, check_schema
    from src.deployment import validate_database_url
    if not test:
        validate_database_url(url)
    else:
        # Test helper must never target a non-disposable host/database.
        from urllib.parse import urlsplit
        target = urlsplit(url)
        if target.hostname not in ("localhost", "127.0.0.1", "::1") or not (
                target.path == "/cr8dig_test" or target.path.startswith("/cr8_")):
            raise ValueError("Test mode requires a disposable local database.")
    with connection(url, admin=True) as db:
        check_schema(db)
        for row in records:
            id_, title, artist, mbid = identity(row)
            db.execute("INSERT INTO cr8dig.recordings VALUES (%s,%s,%s,%s)", (id_, title, artist, mbid))
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO cr8dig.fingerprints VALUES (%s,%s,%s)",
                                   ((id_, digest, frame) for digest, frame in row["fingerprints"]))


def main():
    import os
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build = sub.add_parser("prepare")
    build.add_argument("manifest", type=Path)
    build.add_argument("output", type=Path)
    merge = sub.add_parser("merge-metric")
    merge.add_argument("output", type=Path)
    merge.add_argument("inputs", nargs="+", type=Path)
    merge.add_argument("--label", required=True)
    for action in ("append-local", "append-cloud"):
        p = sub.add_parser(action)
        p.add_argument("batch", type=Path)
        p.add_argument("--reviewed-sha256", required=True)
        p.add_argument("--confirm-append", action="store_true", required=True)
        if action == "append-local":
            p.add_argument("--index", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            print(json.dumps(prepare(args.manifest, args.output), indent=2))
        elif args.action == "merge-metric":
            print(f"Merged {merge_catalogues(args.inputs, args.output, args.label)} metric references.")
        else:
            records = reviewed_batch(args.batch, args.reviewed_sha256)
            if args.action == "append-local":
                append_local(args.index, records)
            else:
                url = os.getenv("CR8_DIG_ADMIN_DATABASE_URL")
                if not url:
                    raise ValueError("Set CR8_DIG_ADMIN_DATABASE_URL in a private administrator shell.")
                append_cloud(url, records)
            print(f"Appended {len(records)} new recordings atomically.")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        parser.exit(1, "Reference preparation/import failed. Check the reviewed manifest, digest, input and target. No existing recording was replaced.\n")
    except Exception as exc:
        # Never print DB/server connections, raw SQL or provenance notes.
        if exc.__class__.__module__.startswith("psycopg"):
            parser.exit(1, "Database append failed; verify permissions, duplicate IDs and schema.\n")
        raise


if __name__ == "__main__":
    main()
