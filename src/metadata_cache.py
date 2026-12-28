"""Bounded, opt-in PostgreSQL snapshots of successful MusicBrainz lookups.

No user search string, raw upstream body, audio or credentials are persisted.
This cache is deliberately independent of the acoustic index and model.
"""
import json
import math
from uuid import UUID

MAX_TRACKS = 100
MAX_BYTES = 65536


class CacheUnavailable(RuntimeError):
    """Fixed message rather than a database exception containing connection data."""


def _uuid(value):
    return str(UUID(str(value)))


def _track(track):
    """Whitelist metadata; never accept arbitrary artwork URLs or upstream fields."""
    title, artist = track["title"], track["artist"]
    if not all(isinstance(s, str) and 1 <= len(s.strip()) <= 512 and "\x00" not in s
               for s in (title, artist)):
        raise ValueError("Invalid track label")
    duration = track.get("duration")
    if duration is not None and (isinstance(duration, bool) or
            not isinstance(duration, (float, int)) or
            not math.isfinite(duration) or not 0 <= duration <= 86400):
        raise ValueError("Invalid duration")
    date = track.get("release_date")
    if date is not None and (not isinstance(date, str) or len(date) > 10 or "\x00" in date):
        raise ValueError("Invalid release date")
    release_id = track.get("release_id")
    return {"id": _uuid(track["id"]), "title": title, "artist": artist,
            "duration": duration, "release_date": date,
            "release_id": _uuid(release_id) if release_id else None}


def snapshot(recording_id, relationships):
    """Reject oversized/inconsistent snapshots rather than quietly truncating edges."""
    focus = _track(relationships["recording"])
    if focus["id"] != _uuid(recording_id):
        raise ValueError("Recording identity mismatch")
    groups = {}
    for key in ("samples_from", "sampled_by"):
        tracks = relationships[key]
        if not isinstance(tracks, list) or len(tracks) > MAX_TRACKS:
            raise ValueError("Invalid relationship group")
        unique = {}
        for track in tracks:
            cleaned = _track(track)
            if cleaned["id"] != focus["id"]:
                unique[cleaned["id"]] = cleaned
        groups[key] = list(unique.values())
    if sum(map(len, groups.values())) > MAX_TRACKS:
        raise ValueError("Too many relationships")
    data = {"recording": focus, **groups}
    # PostgreSQL also checks the stored JSON size; this catches oversized input early.
    if len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode()) > MAX_BYTES:
        raise ValueError("Snapshot too large")
    return data


def _display(track):
    cleaned = _track(track)
    release = cleaned["release_id"]
    return {**cleaned, "search_score": None, "source": "MusicBrainz",
            "artwork_url": f"https://coverartarchive.org/release/{release}/front-250" if release else None}


def _cache_info(times, coverage):
    # Oldest evidence is the conservative freshness marker for combined rows.
    return {"mode": "cached", "coverage": coverage,
            "oldest_fetched_at": min(times).isoformat()}


def _call(settings, operation):
    # Import optional PostgreSQL dependencies only if cloud caching is enabled.
    import psycopg
    from src.cloud_index import connection, check_runtime_role
    from src.acoustic_index import IndexVersionError
    try:
        with connection(settings.database_url) as db:
            check_runtime_role(db)
            privileges = db.execute("""
                SELECT NOT has_schema_privilege(current_user, 'cr8dig_metadata', 'CREATE') AS no_ddl,
                       NOT has_table_privilege(current_user, 'cr8dig_metadata.snapshots',
                          'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS readonly
            """).fetchone()
            if not privileges or not all(privileges.values()):
                raise CacheUnavailable("Metadata cache runtime role is not restricted")
            return operation(db)
    except (psycopg.Error, OSError, IndexVersionError, ValueError, KeyError, TypeError):
        # Do not expose database text, JSON or credentials to the API caller.
        raise CacheUnavailable("Metadata cache unavailable") from None


def store(settings, recording_id, relationships):
    """Only a successful formatted lookup may reach this write-through boundary."""
    try:
        payload = snapshot(recording_id, relationships)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False
    from psycopg.types.json import Jsonb
    _call(settings, lambda db: db.execute(
        "SELECT cr8dig_metadata.store_snapshot(%s, %s)",
        (_uuid(recording_id), Jsonb(payload))))
    return True


def search(settings, query, limit):
    """Literal title/artist substring, not full MusicBrainz/Lucene search.

    No query is retained. A miss during downtime is not evidence that a song
    does not exist. The table and result limit bound the work.
    """
    def load(db):
        return db.execute("""
            WITH matches AS (
                SELECT DISTINCT ON (track->>'id') track, fetched_at
                FROM cr8dig_metadata.snapshots
                CROSS JOIN LATERAL jsonb_array_elements(
                    jsonb_build_array(payload->'recording') ||
                    (payload->'samples_from') || (payload->'sampled_by')) AS t(track)
                WHERE fetched_at >= statement_timestamp() - interval '30 days'
                  AND (strpos(lower(track->>'title'), lower(%s)) > 0
                       OR strpos(lower(track->>'artist'), lower(%s)) > 0
                       OR strpos(lower((track->>'title') || ' ' || (track->>'artist')), lower(%s)) > 0
                       OR strpos(lower((track->>'artist') || ' ' || (track->>'title')), lower(%s)) > 0)
                ORDER BY track->>'id', fetched_at DESC, recording_id
            )
            SELECT track, fetched_at FROM matches
            ORDER BY (lower(track->>'title') = lower(%s)
                      OR lower(track->>'artist') = lower(%s)) DESC,
                     lower(track->>'artist'), lower(track->>'title'), track->>'id'
            LIMIT %s
        """, (query,)*6 + (limit,)).fetchall()
    selected = _call(settings, load)
    if not selected:
        return None
    try:
        return {"results": [_display(row["track"]) for row in selected],
                "cache": _cache_info([row["fetched_at"] for row in selected], "catalogue_subset")}
    except (ValueError, KeyError, TypeError):
        raise CacheUnavailable("Metadata cache unavailable") from None


def relationships(settings, recording_id):
    """Prefer the focal snapshot; otherwise invert documented edges.

    Inversion is factual graph traversal, not a prediction. A reciprocal-only
    result is marked partial, so empty groups do not imply absence of samples.
    """
    target = _uuid(recording_id)
    def load(db):
        return db.execute("""
            SELECT recording_id, fetched_at, payload
            FROM cr8dig_metadata.snapshots
            WHERE fetched_at >= statement_timestamp() - interval '30 days'
              AND (recording_id = %s
                   OR (payload->'samples_from') @> jsonb_build_array(jsonb_build_object('id', %s::text))
                   OR (payload->'sampled_by') @> jsonb_build_array(jsonb_build_object('id', %s::text)))
            ORDER BY fetched_at DESC, recording_id
        """, (target, target, target)).fetchall()
    rows = _call(settings, load)
    if not rows:
        return None
    try:
        direct = next((row for row in rows if str(row["recording_id"]) == target), None)
        if direct:
            payload = snapshot(target, direct["payload"])
            return {"recording": _display(payload["recording"]),
                    **{key: [_display(t) for t in payload[key]] for key in ("samples_from", "sampled_by")},
                    "cache": _cache_info([direct["fetched_at"]], "recording_lookup")}
        focus = None
        groups = {"samples_from": {}, "sampled_by": {}}
        times = []
        for row in rows:
            payload = snapshot(str(row["recording_id"]), row["payload"])
            for origin, inverse in (("samples_from", "sampled_by"), ("sampled_by", "samples_from")):
                for track in payload[origin]:
                    if track["id"] == target:
                        focus = focus or _display(track)
                        related = _display(payload["recording"])
                        groups[inverse].setdefault(related["id"], related)
                        times.append(row["fetched_at"])
        if focus is None:
            return None
        return {"recording": focus, **{key: list(value.values())[:MAX_TRACKS] for key, value in groups.items()},
                "cache": _cache_info(times, "reciprocal_subset")}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise CacheUnavailable("Metadata cache unavailable") from None
