"""Exercise cache semantics independently of real music and network access."""
from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
import requests
from fastapi.testclient import TestClient

from src import metadata_cache as cache, reference_store
from src.api import app as api
from src.deployment import settings_from_env
from src.services.musicbrainz_service import MusicServiceUnavailable
from src.services import musicbrainz_service as service

A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
CLOUD = {
    "CR8_DIG_MODE": "cloud",
    "CR8_DIG_DATABASE_URL": "postgresql://example:dummy@example.invalid/db?sslmode=verify-full&sslrootcert=/unused",
    "CR8_DIG_ALLOWED_ORIGINS": "https://example.invalid",
    "CR8_DIG_METADATA_CACHE": "1",
}


def track(id_, title, artist="Test Artist"):
    return {"id": id_, "title": title, "artist": artist, "duration": 10,
            "release_date": "2026", "release_id": None}


def payload():
    return {"recording": track(A, "Middle"),
            "samples_from": [track(B, "Source")],
            "sampled_by": [track(C, "Later")]}


def test_cache_flag_is_explicit_cloud_only():
    assert not settings_from_env({}).metadata_cache
    assert settings_from_env(CLOUD).metadata_cache
    with pytest.raises(ValueError):
        settings_from_env({"CR8_DIG_METADATA_CACHE": "1"})
    with pytest.raises(ValueError):
        settings_from_env({**CLOUD, "CR8_DIG_METADATA_CACHE": "anything"})


def test_snapshot_whitelist_and_bounded_validation():
    data = payload()
    data["recording"]["artwork_url"] = "https://untrusted.invalid"
    data["recording"]["query"] = "do not retain"
    data["samples_from"].append(data["samples_from"][0])
    cleaned = cache.snapshot(A, data)
    assert cleaned == payload()
    with pytest.raises(ValueError):
        cache.snapshot(B, data)
    data["samples_from"] *= 101
    with pytest.raises(ValueError):
        cache.snapshot(A, data)


def test_cached_search_and_direct_or_reciprocal_provenance(monkeypatch):
    doc = cache.snapshot(A, payload())
    row = {"recording_id": A, "fetched_at": NOW, "payload": doc}
    monkeypatch.setattr(cache, "_call", lambda settings, operation: [row])
    direct = cache.relationships(None, A)
    assert direct["cache"]["coverage"] == "recording_lookup"
    assert [t["id"] for t in direct["samples_from"]] == [B]
    assert [t["id"] for t in direct["sampled_by"]] == [C]
    reverse = cache.relationships(None, B)
    assert reverse["cache"]["coverage"] == "reciprocal_subset"
    assert [t["id"] for t in reverse["sampled_by"]] == [A]
    assert reverse["samples_from"] == []
    later = cache.relationships(None, C)
    assert [t["id"] for t in later["samples_from"]] == [A]
    assert cache.relationships(None, str(uuid4())) is None
    monkeypatch.setattr(cache, "_call", lambda settings, operation: [
        {"track": doc["recording"], "fetched_at": NOW}])
    found = cache.search(None, "Middle", 1)
    assert found["cache"] == {"mode": "cached", "coverage": "catalogue_subset",
                              "oldest_fetched_at": NOW.isoformat()}
    assert found["results"][0]["search_score"] is None


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(api, "SETTINGS", settings_from_env(CLOUD))
    monkeypatch.setattr(reference_store, "budget", lambda *_: True)
    def unavailable(*args):
        raise MusicServiceUnavailable("read_timeout", None, 15)
    monkeypatch.setattr(api, "search_recordings", unavailable)
    monkeypatch.setattr(api, "get_sample_relationships", unavailable)


def test_api_cache_hit_and_miss(configured, monkeypatch):
    info = {"mode": "cached", "coverage": "catalogue_subset", "oldest_fetched_at": NOW.isoformat()}
    monkeypatch.setattr(cache, "search", lambda *_: {"results": [track(A, "Middle")], "cache": info})
    monkeypatch.setattr(cache, "relationships", lambda *_: {**payload(), "cache": {
        **info, "coverage": "recording_lookup"}})
    store = Mock()
    monkeypatch.setattr(cache, "store", store)
    with TestClient(api.app) as client:
        response = client.get("/search?q=middle")
        assert response.status_code == 200 and response.json()["cache"] == info
        assert response.json()["count"] == 1
        response = client.get(f"/recordings/{A}/samples")
        assert response.status_code == 200 and response.json()["cache"]["coverage"] == "recording_lookup"
        store.assert_not_called()  # never turn stale evidence into fresh data
        monkeypatch.setattr(cache, "search", lambda *_: None)
        response = client.get("/search?q=not+cached")
        assert response.status_code == 503 and response.headers["retry-after"] == "15"


def test_live_results_survive_optional_cache_failure(configured, monkeypatch, caplog):
    monkeypatch.setattr(api, "get_sample_relationships", lambda *_: payload())
    def broken(*args):
        raise cache.CacheUnavailable("do not disclose")
    monkeypatch.setattr(cache, "store", broken)
    with TestClient(api.app) as client:
        response = client.get(f"/recordings/{A}/samples")
        assert response.status_code == 200 and "cache" not in response.json()
        assert "do not disclose" not in caplog.text
    monkeypatch.setattr(cache, "search", broken)
    with TestClient(api.app) as client:
        response = client.get("/search?q=private")
        assert response.status_code == 503
        assert "private" not in caplog.text


def test_not_found_is_not_overridden_by_cache(configured, monkeypatch):
    def missing(*args):
        response = requests.Response()
        response.status_code = 404
        raise requests.HTTPError(response=response)
    monkeypatch.setattr(api, "get_sample_relationships", missing)
    lookup = Mock()
    monkeypatch.setattr(cache, "relationships", lookup)
    with TestClient(api.app) as client:
        assert client.get(f"/recordings/{A}/samples").status_code == 404
    lookup.assert_not_called()


@pytest.mark.parametrize("error,reason", [
    (requests.exceptions.ConnectTimeout("sensitive"), "connect_timeout"),
    (requests.exceptions.ReadTimeout("sensitive"), "read_timeout"),
])
def test_timeout_phase_is_safe_and_classified(monkeypatch, error, reason):
    monkeypatch.setattr(service, "_CACHE", service.OrderedDict())
    monkeypatch.setattr(service, "_cooldown", None)
    monkeypatch.setattr(service, "_last_request", float("-inf"))
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: 100, sleep=lambda _: None))
    get = Mock(side_effect=error)
    monkeypatch.setattr(service.requests, "get", get)
    with pytest.raises(MusicServiceUnavailable) as failure:
        service.search_recordings("private")
    assert failure.value.reason == reason and failure.value.upstream_status is None
    assert get.call_count == 2 and "sensitive" not in str(failure.value)


def test_postgres_metadata_cache_round_trip():
    # Same guard as the acoustic integration test: no hosted database,
    # no production secrets, only the disposable local CI database.
    import os
    from urllib.parse import urlsplit
    url = os.environ.get("CR8_DIG_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    parsed = urlsplit(url)
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1") or not (
            parsed.path.startswith("/cr8_") or parsed.path == "/cr8dig_test"):
        pytest.fail("Refusing non-disposable database")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from psycopg.types.json import Jsonb
    from src import cloud_index
    from src.provision_cloud import create_runtime_role

    cloud_index.initialise(url)
    with cloud_index.connection(url, admin=True) as db:
        db.execute((Path(__file__).resolve().parents[1] / "supabase/migrations/20261228155856_cr8dig_metadata_cache.sql")
                   .read_text(), prepare=False)
        db.execute("DELETE FROM cr8dig_metadata.snapshots")
    role, password = "cr8_cache_" + uuid4().hex, uuid4().hex + uuid4().hex
    assert create_runtime_role(url, role, password)
    runtime = make_conninfo(url, user=role, password=password)
    settings = replace(settings_from_env(CLOUD), database_url=runtime)
    try:
        assert cache.store(settings, A, payload())
        assert cache.search(settings, "test artist", 2)["results"][0]["artist"] == "Test Artist"
        assert len(cache.search(settings, "test artist", 2)["results"]) == 2
        assert cache.search(settings, "%", 5) is None  # literal substring, no wildcard
        assert cache.search(settings, "' OR 1=1 --", 5) is None
        assert cache.relationships(settings, B)["sampled_by"][0]["id"] == A
        assert cache.relationships(settings, C)["samples_from"][0]["id"] == A
        assert cache.relationships(settings, A)["cache"]["coverage"] == "recording_lookup"
        for statement in ("DELETE FROM cr8dig_metadata.snapshots",
                          "UPDATE cr8dig_metadata.snapshots SET fetched_at=now()",
                          "CREATE TABLE cr8dig_metadata.evil (id integer)",
                          "DELETE FROM cr8dig.fingerprints"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), psycopg.connect(runtime) as db:
                db.execute(statement)
        with pytest.raises(cache.CacheUnavailable):
            cache.search(replace(settings, database_url=url), "test", 1)
        with pytest.raises(psycopg.errors.InvalidParameterValue), psycopg.connect(runtime) as db:
            db.execute("SELECT cr8dig_metadata.store_snapshot(%s, %s)", (A, Jsonb({"query": "private"})))
        invalid = payload()
        invalid["samples_from"][0]["query"] = "must not be stored"
        with pytest.raises(psycopg.errors.InvalidParameterValue), psycopg.connect(runtime) as db:
            db.execute("SELECT cr8dig_metadata.store_snapshot(%s, %s)", (A, Jsonb(invalid)))
        # Expiration makes it a miss, rather than living forever as current data.
        with cloud_index.connection(url, admin=True) as db:
            db.execute("UPDATE cr8dig_metadata.snapshots SET fetched_at=now()-interval '31 days'")
        assert cache.search(settings, "test artist", 5) is None
        assert cache.relationships(settings, A) is None
        # Bounded eviction on the actual server; invalid writes never enlarge the cache.
        with psycopg.connect(runtime) as db:
            for _ in range(205):
                id_ = str(uuid4())
                doc = {"recording": track(id_, "Synthetic metadata"), "samples_from": [], "sampled_by": []}
                db.execute("SELECT cr8dig_metadata.store_snapshot(%s, %s)", (id_, Jsonb(doc)))
            assert db.execute("SELECT count(*) FROM cr8dig_metadata.snapshots").fetchone()[0] == 200
    finally:
        with cloud_index.connection(url, admin=True) as db:
            db.execute("DELETE FROM cr8dig_metadata.snapshots")
            db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
