import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.deployment import settings_from_env
from src import reference_store
from src.api import app as api

CLOUD = {
    "CR8_DIG_MODE": "cloud",
    "CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db?sslmode=require",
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


@pytest.mark.parametrize("overrides", [
    {"CR8_DIG_DATABASE_URL": ""},
    {"CR8_DIG_DATABASE_URL": "postgresql://user:secret@example.invalid/db"},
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


@pytest.mark.skipif(not os.environ.get("CR8_DIG_TEST_POSTGRES_URL"),
                    reason="Requires a disposable PostgreSQL database")
def test_postgres_round_trip(tmp_path):
    # Never point this opt-in test at a production database.
    from src import cloud_index, acoustic_index
    from src.acoustic_features import SAMPLE_RATE, fingerprint_audio
    from src.demo_index import make_demo
    from src.cloud_admin import migrate_local
    url = os.environ["CR8_DIG_TEST_POSTGRES_URL"]
    cloud_index.initialise(url)
    if cloud_index.count_recordings(url) != 0:
        pytest.fail("The test needs an empty disposable database.")
    path = tmp_path / "test.sqlite3"
    audio = make_demo(18)
    fingerprints = fingerprint_audio(audio, SAMPLE_RATE)
    recording_id = str(uuid.uuid4())
    acoustic_index.register_recording(path, recording_id, "Amber", "Synth Lab", fingerprints)
    migrate_local(url, path)
    assert cloud_index.count_recordings(url) == 1
    query = fingerprint_audio(audio[4*SAMPLE_RATE:11*SAMPLE_RATE], SAMPLE_RATE)
    assert cloud_index.recognise(url, query) == acoustic_index.recognise(path, query)
    scope = "test-" + str(uuid.uuid4())
    assert cloud_index.take_budget(url, scope, 1)
    assert not cloud_index.take_budget(url, scope, 1)
