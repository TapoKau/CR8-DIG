import os
import math
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from uuid import UUID

import requests

BASE_URL = "https://musicbrainz.org/ws/2"
HEADERS = {
    "User-Agent": "CR8-DIG/0.2 (" + os.getenv(
        "MUSICBRAINZ_CONTACT", "https://github.com/TapoKau/CR8-DIG"
    ) + ")"
}

# MusicBrainz limits clients to roughly one request per second. The lock
# covers the whole upstream attempt, including retries, so concurrent users
# cannot bypass that spacing. Cache only successful payloads.
_LOCK = threading.Lock()
_CACHE = OrderedDict()
_CACHE_TTL = 300
_CACHE_LIMIT = 128
_MIN_INTERVAL = 1.1
_MAX_ATTEMPTS = 2
_HTTP_TIMEOUT = (3, 5)  # connection and socket-read timeouts, seconds
_DEFAULT_COOLDOWN = 15
_last_request = float("-inf")
_cooldown = None  # (monotonic deadline, fixed reason, upstream HTTP status)


class MusicServiceUnavailable(requests.RequestException):
    """A classified failure which contains no raw upstream URL or response."""

    def __init__(self, reason, upstream_status=None, retry_after=None):
        super().__init__("Music service temporarily unavailable.")
        self.reason = reason
        self.upstream_status = upstream_status
        self.retry_after = retry_after


def retry_delay(header, default=_DEFAULT_COOLDOWN):
    """Accept Retry-After seconds or HTTP dates; malformed hints use a default."""
    if header:
        try:
            if header.isascii() and header.isdecimal():
                delay = int(header)
            else:
                date = parsedate_to_datetime(header)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                delay = math.ceil((date - datetime.now(timezone.utc)).total_seconds())
            # Keep the cooldown finite even if a provider sends a bad hint.
            return min(86400, max(1, delay))
        except (ValueError, OverflowError, TypeError, AttributeError):
            pass
    return default


def _unavailable(reason, status=None, delay=_DEFAULT_COOLDOWN):
    global _cooldown
    _cooldown = (time.monotonic() + delay, reason, status)
    return MusicServiceUnavailable(reason, status, delay)


def _validate_payload(path, data):
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    if path == "/recording":
        records = data.get("recordings")
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise ValueError("Invalid recording search response")
    elif not data.get("id") or not isinstance(data.get("relations", []), list):
        raise ValueError("Invalid recording lookup response")


def request_json(path, parameters):
    global _last_request, _cooldown
    key = (path, tuple(sorted(parameters.items())))
    with _LOCK:
        now = time.monotonic()
        cached = _CACHE.get(key)
        if cached and now - cached[0] < _CACHE_TTL:
            _CACHE.move_to_end(key)
            return cached[1]
        # A provider requesting a pause must not receive a new request for
        # every different search term. Cached successes remain usable.
        if _cooldown is not None:
            deadline, reason, status = _cooldown
            if now < deadline:
                raise MusicServiceUnavailable(reason, status, math.ceil(deadline - now))
            _cooldown = None

        for attempt in range(_MAX_ATTEMPTS):
            time.sleep(max(0, _MIN_INTERVAL - (time.monotonic() - _last_request)))
            _last_request = time.monotonic()
            try:
                response = requests.get(
                    BASE_URL + path, params=parameters, headers=HEADERS,
                    timeout=_HTTP_TIMEOUT, allow_redirects=False,
                )
            except requests.exceptions.SSLError:
                # Never relax certificate verification to resolve a TLS failure.
                raise _unavailable("tls", delay=60) from None
            except (requests.Timeout, requests.ConnectionError) as error:
                if isinstance(error, requests.exceptions.ConnectTimeout):
                    reason = "connect_timeout"
                elif isinstance(error, requests.exceptions.ReadTimeout):
                    reason = "read_timeout"
                else:
                    reason = "timeout" if isinstance(error, requests.Timeout) else "network"
                if attempt + 1 < _MAX_ATTEMPTS:
                    continue
                raise _unavailable(reason) from None
            except requests.RequestException:
                raise _unavailable("transport") from None

            status = response.status_code
            if status == 404 and path.startswith("/recording/"):
                raise requests.HTTPError("Recording not found.", response=response)
            if status in (429, 503):
                # 503 can signal MusicBrainz rate limiting. Do not immediately
                # retry it or rotate IPs; honor the provider's requested pause.
                reason = "throttled" if status == 429 else "upstream_unavailable"
                raise _unavailable(reason, status, retry_delay(response.headers.get("Retry-After")))
            if status in (401, 403):
                raise _unavailable("access_denied", status, retry_delay(response.headers.get("Retry-After"), 60))
            if status in (502, 504) and not response.headers.get("Retry-After") and attempt + 1 < _MAX_ATTEMPTS:
                continue
            if not 200 <= status < 300:
                raise _unavailable("upstream_http", status, retry_delay(response.headers.get("Retry-After")))
            try:
                data = response.json()
                _validate_payload(path, data)
            except ValueError:
                raise _unavailable("invalid_response", status) from None
            break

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
