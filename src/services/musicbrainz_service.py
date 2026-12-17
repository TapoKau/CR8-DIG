import os
import threading
import time
from collections import OrderedDict
from uuid import UUID

import requests

BASE_URL = "https://musicbrainz.org/ws/2"
HEADERS = {
    "User-Agent": "CR8-DIG/0.2 (" + os.getenv(
        "MUSICBRAINZ_CONTACT", "https://github.com/TapoKau/CR8-DIG"
    ) + ")"
}

# MusicBrainz limits clients to roughly one request per second.
# Cache successful calls for five minutes; never cache failures.
_LOCK = threading.Lock()
_CACHE = OrderedDict()
_CACHE_TTL = 300
_CACHE_LIMIT = 128
_last_request = float("-inf")


def request_json(path, parameters):
    global _last_request
    key = (path, tuple(sorted(parameters.items())))
    with _LOCK:
        now = time.monotonic()
        cached = _CACHE.get(key)
        if cached and now - cached[0] < _CACHE_TTL:
            _CACHE.move_to_end(key)
            return cached[1]
        # Serialize upstream calls, including concurrent browser requests.
        time.sleep(max(0, 1.1 - (now - _last_request)))
        _last_request = time.monotonic()
        response = requests.get(
            BASE_URL + path,
            params=parameters,
            headers=HEADERS,
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        _CACHE[key] = (time.monotonic(), data)
        _CACHE.move_to_end(key)
        if len(_CACHE) > _CACHE_LIMIT:
            _CACHE.popitem(last=False)
        return data


def search_recordings(query, limit=5):
    return request_json(
        "/recording", {"query": query, "fmt": "json", "limit": limit}
    ).get("recordings", [])


def _artwork(recording):
    # Prefer an official release with known front art. If the archive
    # has no image for this release, the frontend supplies a fallback.
    releases = recording.get("releases") or []
    ordered = sorted(
        releases,
        key=lambda release: (
            not (release.get("cover-art-archive") or {}).get("front", False),
            release.get("status") != "Official",
            release.get("date") or "9999",
        ),
    )
    for release in ordered:
        try:
            release_id = str(UUID(release.get("id", "")))
        except (ValueError, TypeError, AttributeError):
            continue
        return release_id, "https://coverartarchive.org/release/" + release_id + "/front-250"
    return None, None


def format_recording(recording):
    artist_credits = recording.get("artist-credit") or []
    artists = "".join(
        (credit.get("name") or (credit.get("artist") or {}).get("name", ""))
        + (credit.get("joinphrase") or "")
        for credit in artist_credits
    )
    duration_ms = recording.get("length")
    release_id, artwork_url = _artwork(recording)
    return {
        "id": recording.get("id"),
        "title": recording.get("title") or "Unknown title",
        "artist": artists or "Unknown artist",
        "duration": duration_ms / 1000 if duration_ms is not None else None,
        "release_date": recording.get("first-release-date"),
        "search_score": recording.get("score"),
        "release_id": release_id,
        "artwork_url": artwork_url,
    }


def get_sample_relationships(recording_id):
    data = request_json(
        "/recording/" + str(UUID(recording_id)),
        {"inc": "recording-rels+artist-credits+releases", "fmt": "json"},
    )
    groups = {"samples_from": [], "sampled_by": []}
    seen = {"samples_from": set(), "sampled_by": set()}

    for relation in data.get("relations", []):
        if relation.get("type") != "samples material":
            continue
        recording = relation.get("recording") or {}
        if not recording.get("id"):
            continue
        key = {"forward": "samples_from", "backward": "sampled_by"}.get(
            relation.get("direction")
        )
        if not key or recording["id"] in seen[key]:
            continue
        seen[key].add(recording["id"])
        groups[key].append({**format_recording(recording), "source": "MusicBrainz"})

    return {"recording": format_recording(data), **groups}
