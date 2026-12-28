"""Sample discovery tests are deterministic and never call the live service."""
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from src.services import musicbrainz_service as service

RECORDING = "567671b0-53f8-4314-91bc-fae87cd0197b"
RELEASE = "699ee332-9761-457e-b5b1-3308102d7ec6"
ORIGINAL = "ea23947f-d37b-4a67-8759-33df26267cb1"
LATER = "883fc38e-8472-49af-84b1-6f706b665199"


def test_recording_artwork_and_artist_credit():
    track = service.format_recording({
        "id": RECORDING, "title": "Test recording",
        "artist-credit": [
            {"artist": {"name": "First"}, "joinphrase": " & "},
            {"name": "Second"},
        ],
        "length": 90000,
        "releases": [
            {"id": "invalid", "status": "Official", "date": "1900"},
            {"id": RELEASE, "status": "Official", "date": "2006"},
        ],
    })
    assert track["artist"] == "First & Second"
    assert track["duration"] == 90
    assert track["release_id"] == RELEASE
    assert track["artwork_url"] == f"https://coverartarchive.org/release/{RELEASE}/front-250"


def test_artwork_missing():
    track = service.format_recording({"id": RECORDING})
    assert track["artwork_url"] is None
    assert track["artist"] == "Unknown artist"


def test_both_directions_deduplicate_and_ignore_other_relationships():
    original = {"id": ORIGINAL, "title": "Source"}
    later = {"id": LATER, "title": "Later use"}
    sample = {"type": "samples material", "direction": "forward", "recording": original}
    data = {
        "id": RECORDING, "title": "Focus",
        "relations": [
            sample, sample,
            {"type": "samples material", "direction": "backward", "recording": later},
            {"type": "cover", "direction": "forward", "recording": later},
            {"type": "samples material", "direction": "forward"},
        ],
    }
    with patch.object(service, "request_json", return_value=data) as request:
        result = service.get_sample_relationships(RECORDING)
    assert result["recording"]["id"] == RECORDING
    assert [item["id"] for item in result["samples_from"]] == [ORIGINAL]
    assert [item["id"] for item in result["sampled_by"]] == [LATER]
    assert "releases" in request.call_args.args[1]["inc"]


@pytest.fixture
def clock(monkeypatch):
    # No actual sleeping or global clock changes. Each scenario starts with
    # an empty process cache and a closed circuit, independent of test order.
    state = SimpleNamespace(now=100.0)
    def advance(seconds):
        state.now += seconds
    state.advance = advance
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: state.now, sleep=advance))
    monkeypatch.setattr(service, "_CACHE", service.OrderedDict())
    monkeypatch.setattr(service, "_last_request", float("-inf"))
    monkeypatch.setattr(service, "_cooldown", None)
    return state


def response(status=200, payload=None, retry_after=None):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps({"recordings": []} if payload is None else payload).encode()
    if retry_after is not None:
        result.headers["Retry-After"] = retry_after
    return result


def test_successful_requests_are_cached(clock):
    with patch.object(service.requests, "get", return_value=response()) as get:
        assert service.search_recordings("test") == []
        assert service.search_recordings("test") == []
        assert get.call_count == 1
        clock.advance(service._CACHE_TTL)
        assert service.search_recordings("test") == []
        assert get.call_count == 2


@pytest.mark.parametrize("failure", [requests.ConnectionError("private url"), requests.Timeout("private url"), response(502), response(504)])
def test_transient_transport_retried_once_with_spacing(clock, failure):
    times = []
    def upstream(*args, **kwargs):
        times.append(clock.now)
        if len(times) == 1:
            if isinstance(failure, Exception):
                raise failure
            return failure
        return response()
    with patch.object(service.requests, "get", side_effect=upstream) as get:
        assert service.search_recordings("test") == []
        assert get.call_count == 2
        assert times[1] - times[0] == pytest.approx(service._MIN_INTERVAL)
        assert get.call_args.kwargs["timeout"] == (3, 5)
        assert not get.call_args.kwargs["allow_redirects"]
        assert get.call_args.kwargs.get("verify", True) is True


def test_failed_requests_are_not_cached_and_recover_after_cooldown(clock):
    with patch.object(service.requests, "get", side_effect=[requests.ConnectionError("private URL"), requests.ConnectionError("offline"), response()]) as get:
        with pytest.raises(service.MusicServiceUnavailable) as first:
            service.search_recordings("test")
        assert first.value.reason == "network"
        assert "private URL" not in str(first.value)
        assert get.call_count == 2
        with pytest.raises(service.MusicServiceUnavailable):
            service.search_recordings("different search")
        assert get.call_count == 2
        assert not service._CACHE
        clock.advance(first.value.retry_after)
        assert service.search_recordings("test") == []
        assert get.call_count == 3


@pytest.mark.parametrize("status,reason", [(429, "throttled"), (503, "upstream_unavailable"), (403, "access_denied"), (502, "upstream_http")])
def test_provider_cooldown_honors_retry_after_across_queries(clock, status, reason):
    with patch.object(service.requests, "get", side_effect=[response(), response(status, retry_after="40"), response()]) as get:
        assert service.search_recordings("cached") == []
        with pytest.raises(service.MusicServiceUnavailable) as failure:
            service.search_recordings("unavailable")
        assert (failure.value.reason, failure.value.upstream_status, failure.value.retry_after) == (reason, status, 40)
        assert get.call_count == 2
        assert service.search_recordings("cached") == []
        clock.advance(10)
        with pytest.raises(service.MusicServiceUnavailable) as second:
            service.get_sample_relationships(RECORDING)
        assert second.value.retry_after == 30
        assert get.call_count == 2
        clock.advance(30)
        assert service.search_recordings("unavailable") == []
        assert get.call_count == 3


@pytest.mark.parametrize("retry_after,expected", [(None, 15), ("invalid", 15), ("0", 1), ("9999999", 86400)])
def test_retry_after_seconds_and_invalid_values(retry_after, expected):
    assert service.retry_delay(retry_after) == expected


def test_retry_after_http_date():
    header = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=45), usegmt=True)
    assert 43 <= service.retry_delay(header) <= 45


@pytest.mark.parametrize("failure,reason", [(requests.exceptions.SSLError("private cert"), "tls"), (response(200, {"error": "bad payload"}), "invalid_response"), (response(302), "upstream_http")])
def test_non_retryable_failures_dont_leak_or_cache(clock, failure, reason):
    with patch.object(service.requests, "get") as get:
        if isinstance(failure, Exception):
            get.side_effect = failure
        else:
            get.return_value = failure
        with pytest.raises(service.MusicServiceUnavailable) as error:
            service.search_recordings("secret query")
        assert error.value.reason == reason
        assert "secret query" not in str(error.value)
        assert get.call_count == 1
        assert not service._CACHE


def test_recording_404_is_not_an_outage(clock):
    with patch.object(service.requests, "get", side_effect=[response(404), response()]) as get:
        with pytest.raises(requests.HTTPError) as error:
            service.get_sample_relationships(RECORDING)
        assert error.value.response.status_code == 404
        assert service.search_recordings("test") == []
        assert get.call_count == 2


def test_persistent_gateway_failure_is_bounded(clock):
    with patch.object(service.requests, "get", return_value=response(502)) as get:
        with pytest.raises(service.MusicServiceUnavailable) as failure:
            service.search_recordings("test")
        assert get.call_count == 2
        assert failure.value.upstream_status == 502
        assert failure.value.retry_after == 15


def test_non_json_response_is_classified_without_disclosing_body(clock):
    invalid = response()
    invalid._content = b"private upstream HTML"
    with patch.object(service.requests, "get", return_value=invalid):
        with pytest.raises(service.MusicServiceUnavailable) as failure:
            service.search_recordings("test")
        assert failure.value.reason == "invalid_response"
        assert "private upstream HTML" not in str(failure.value)


def test_concurrent_searches_share_provider_cooldown(clock):
    from concurrent.futures import ThreadPoolExecutor

    def lookup(term):
        with pytest.raises(service.MusicServiceUnavailable) as error:
            service.search_recordings(term)
        return error.value.upstream_status

    with patch.object(service.requests, "get", return_value=response(503)) as get:
        with ThreadPoolExecutor(max_workers=4) as workers:
            assert list(workers.map(lookup, ["one", "two", "three", "four"])) == [503] * 4
        assert get.call_count == 1
