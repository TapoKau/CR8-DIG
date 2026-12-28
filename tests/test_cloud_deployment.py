import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from src.deployment import settings_from_env
from src import reference_store
from src.api import app as api

CLOUD = {
    "CR8_DIG_MODE": "cloud",
    "CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db?sslmode=verify-full&sslrootcert=/fake/ca.crt",
    "CR8_DIG_ALLOWED_ORIGINS": "https://cr8-dig.vercel.app",
}


def test_local_preserves_development():
    config = settings_from_env({})
    assert not config.cloud
    assert "http://localhost:5173" in config.origins
    assert reference_store.budget(config, "recognition", 1)


def test_cloud_requirements():
    config = settings_from_env(CLOUD)
    assert config.cloud
    assert config.origins == ("https://cr8-dig.vercel.app",)
    assert config.recognition_limit == 12
    assert config.metadata_limit == 45
    assert "secret" not in repr(config)


@pytest.mark.parametrize("overrides", [
    {"CR8_DIG_DATABASE_URL": ""},
    {"CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db"},
    {"CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db?sslmode=require"},
    {"CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db?sslmode=verify-full"},
    {"CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db?sslmode=verify-full&sslrootcert=/fake/ca.crt&host=other.invalid"},
    {"CR8_DIG_ADMIN_DATABASE_URL": "never-in-runtime"},
    {"CR8_DIG_ALLOWED_ORIGINS": ""},
    {"CR8_DIG_ALLOWED_ORIGINS": "*"},
    {"CR8_DIG_ALLOWED_ORIGINS": "http://example.com"},
    {"CR8_DIG_ALLOWED_ORIGINS": "https://example.com/path"},
    {"CR8_DIG_METADATA_PER_MINUTE": "0"},
    {"CR8_DIG_MODE": "local"},
])
def test_unsafe_configuration_rejected(overrides):
    with pytest.raises(ValueError):
        settings_from_env({**CLOUD, **overrides})


def test_cloud_budget_blocks_upstream(monkeypatch):
    monkeypatch.setattr(api, "SETTINGS", settings_from_env(CLOUD))
    monkeypatch.setattr(reference_store, "budget", lambda *_: False)
    with TestClient(api.app) as client:
        response = client.get("/search?q=J+Dilla")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"
        response = client.post("/recognition", content=b"fake",
                               headers={"Content-Type": "audio/wav"})
        assert response.status_code == 429


def test_cloud_unavailable_hides_details(monkeypatch):
    monkeypatch.setattr(api, "SETTINGS", settings_from_env(CLOUD))
    def unavailable(*args):
        raise reference_store.StoreUnavailable("internal secret")
    monkeypatch.setattr(reference_store, "budget", unavailable)
    monkeypatch.setattr(reference_store, "count", unavailable)
    with TestClient(api.app) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/ready")
        assert response.status_code == 503
        assert "internal secret" not in response.text
        assert client.get("/search?q=test").status_code == 503


def test_ready_local(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "SETTINGS", settings_from_env({}))
    monkeypatch.setenv("CR8_DIG_INDEX", str(tmp_path / "empty.sqlite"))
    with TestClient(api.app) as client:
        assert client.get("/ready").json() == {
            "status": "ready", "mode": "local", "indexed_recordings": 0}


def test_metadata_backpressure(monkeypatch):
    from unittest.mock import Mock
    upstream = Mock()
    monkeypatch.setattr(api, "search_recordings", upstream)
    assert api.METADATA_SLOTS.acquire(blocking=False)
    assert api.METADATA_SLOTS.acquire(blocking=False)
    try:
        with TestClient(api.app) as client:
            response = client.get("/search?q=test")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "5"
        upstream.assert_not_called()
    finally:
        api.METADATA_SLOTS.release()
        api.METADATA_SLOTS.release()


@pytest.mark.parametrize("route,method", [
    ("/search?q=private-search-term", "search_recordings"),
    ("/recordings/567671b0-53f8-4314-91bc-fae87cd0197b/samples", "get_sample_relationships"),
])
def test_provider_outage_has_safe_correlated_diagnostics(monkeypatch, caplog, route, method):
    from src.services.musicbrainz_service import MusicServiceUnavailable

    monkeypatch.setattr(api, "SETTINGS", settings_from_env({}))
    def unavailable(*args):
        raise MusicServiceUnavailable("upstream_unavailable", 503, 40)
    monkeypatch.setattr(api, method, unavailable)
    with TestClient(api.app) as client:
        response = client.get(route)
        assert response.status_code == 503
        assert response.json() == {"detail": "Music service temporarily unavailable."}
        assert response.headers["retry-after"] == "40"
        assert client.get("/health").status_code == 200
    expected = f"request_id={response.headers['x-request-id']} provider=musicbrainz reason=upstream_unavailable upstream_status=503 retry_after=40"
    assert expected in caplog.text
    assert "private-search-term" not in caplog.text


def test_response_correlation_and_privacy_headers():
    with TestClient(api.app) as client:
        first = client.get("/health", headers={"X-Request-ID": "untrusted-id"})
        second = client.get("/health")
    assert first.headers["x-request-id"] != "untrusted-id"
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    assert first.headers["cache-control"] == "no-store"
    assert first.headers["x-content-type-options"] == "nosniff"


@pytest.mark.skipif(not os.environ.get("CR8_DIG_TEST_POSTGRES_URL"),
                    reason="Requires a disposable PostgreSQL database")
def test_postgres_round_trip(tmp_path, monkeypatch):
    # Opt-in only. Use an empty disposable database, never a live deployment.
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from src import cloud_index, acoustic_index
    from src.acoustic_features import SAMPLE_RATE, fingerprint_audio
    from src.demo_index import make_demo
    from src.cloud_admin import migrate_local
    from src.provision_cloud import create_runtime_role
    url = os.environ["CR8_DIG_TEST_POSTGRES_URL"]
    target = urlsplit(url)
    if target.hostname not in ("localhost", "127.0.0.1", "::1") or not (
            target.path.startswith("/cr8_") or target.path == "/cr8dig_test"):
        pytest.fail("Refusing to run against anything except a named local disposable database.")
    cloud_index.initialise(url)
    if cloud_index.count_recordings(url, admin=True) != 0:
        pytest.fail("The test needs an empty disposable database.")

    # A real restricted login, not a mocked cursor or an owner connection.
    role = "cr8_test_" + uuid.uuid4().hex
    password = uuid.uuid4().hex + uuid.uuid4().hex
    assert create_runtime_role(url, role, password)
    runtime = make_conninfo(url, user=role, password=password)
    try:
        # Existing role is never silently re-keyed; original password still works.
        assert not create_runtime_role(url, role, "A" * 32)
        path = tmp_path / "test.sqlite3"
        audio = make_demo(18)
        fingerprints = fingerprint_audio(audio, SAMPLE_RATE)
        recording_id = str(uuid.uuid4())
        acoustic_index.register_recording(path, recording_id, "Amber", "Synth Lab", fingerprints)
        migrate_local(url, path)
        assert cloud_index.count_recordings(runtime) == 1
        query = fingerprint_audio(audio[4*SAMPLE_RATE:11*SAMPLE_RATE], SAMPLE_RATE)
        assert cloud_index.recognise(runtime, query) == acoustic_index.recognise(path, query)

        # Exercise the full HTTP recognition endpoint using the restricted login.
        from dataclasses import replace
        from src.demo_index import write_demo
        clip = tmp_path / "clip.wav"
        write_demo(clip, audio[4*SAMPLE_RATE:11*SAMPLE_RATE])
        monkeypatch.setattr(api, "SETTINGS", replace(settings_from_env(CLOUD), database_url=runtime))
        with TestClient(api.app) as client:
            ready = client.get("/ready")
            assert ready.status_code == 200 and ready.json()["indexed_recordings"] == 1
            response = client.post("/recognition", content=clip.read_bytes(),
                                   headers={"Content-Type": "audio/wav"})
            assert response.status_code == 200
            assert response.json()["matches"][0]["id"] == recording_id
            assert response.json()["matches"][0]["offset_seconds"] == pytest.approx(4, abs=.08)
        with pytest.raises(acoustic_index.IndexVersionError):
            cloud_index.count_recordings(url)  # owner is rejected by the runtime path
        for forbidden in ["DELETE FROM cr8dig.recordings", "UPDATE cr8dig.fingerprints SET frame=0",
                          "CREATE TABLE cr8dig.evil(id integer)",
                          "SELECT * FROM cr8dig.request_budget"]:
            with psycopg.connect(runtime) as db:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    db.execute(forbidden)

        # Concurrent requests share one database-backed budget, irrespective of process.
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: cloud_index.take_budget(runtime, "metadata", 3),
                                        range(8)))
        assert sum(results) == 3
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            cloud_index.take_budget(runtime, "invalid-scope", 3)
    finally:
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
