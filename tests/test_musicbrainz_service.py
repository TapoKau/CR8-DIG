"""Sample discovery tests are deterministic and never call the live service."""
from unittest.mock import patch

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


def test_successful_requests_are_cached():
    with (
        patch.object(service, "_CACHE", service.OrderedDict()),
        patch.object(service, "_last_request", float("-inf")),
        patch.object(service.requests, "get") as get,
    ):
        get.return_value.json.return_value = {"recordings": []}
        assert service.search_recordings("test") == []
        assert service.search_recordings("test") == []
        assert get.call_count == 1


def test_failed_requests_are_not_cached():
    import requests
    with (
        patch.object(service, "_CACHE", service.OrderedDict()),
        patch.object(service, "_last_request", float("-inf")),
        patch.object(service.time, "sleep"),
        patch.object(service.requests, "get") as get,
    ):
        get.side_effect = [requests.ConnectionError("offline"), get.return_value]
        get.return_value.json.return_value = {"recordings": []}
        try:
            service.search_recordings("test")
        except requests.ConnectionError:
            pass
        else:
            raise AssertionError("Expected the connection failure")
        assert service.search_recordings("test") == []
        assert get.call_count == 2
