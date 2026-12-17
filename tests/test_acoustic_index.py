"""Deterministic recognition tests using original, generated test signals only."""
import io
import wave

import numpy as np
import pytest
from scipy.signal import resample_poly
from fastapi.testclient import TestClient

from src.acoustic_features import SAMPLE_RATE, fingerprint_audio, read_pcm_wav, MAX_QUERY_BYTES
from src.acoustic_index import count_recordings, recognise, register_recording
from src.demo_index import make_demo
from src.api.app import app


def wav_bytes(audio, sample_rate=SAMPLE_RATE):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(np.round(np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    path = tmp_path_factory.mktemp("acoustic") / "test.sqlite3"
    amber = make_demo(18)
    ruby = make_demo(89)
    for identifier, audio in [("amber", amber), ("ruby", ruby)]:
        register_recording(path, identifier, identifier.title(), "Synth Lab",
                           fingerprint_audio(audio, SAMPLE_RATE))
    return path, amber, ruby


def excerpt(audio):
    return audio[4 * SAMPLE_RATE:11 * SAMPLE_RATE]


def test_persistent_reference_and_offset(library):
    path, amber, _ = library
    result = recognise(path, fingerprint_audio(excerpt(amber), SAMPLE_RATE))
    assert count_recordings(path) == 2
    assert result["status"] == "match"
    match = result["matches"][0]
    assert match["id"] == "amber"
    assert match["offset_seconds"] == pytest.approx(4.0, abs=.08)
    assert 0 < match["query_coverage"] <= 1


@pytest.mark.parametrize("change", ["volume", "noise", "resample", "unaligned"])
def test_minor_signal_changes(library, change):
    path, amber, _ = library
    clip = excerpt(amber)
    rate = SAMPLE_RATE
    if change == "volume":
        clip = clip * .2
    elif change == "noise":
        clip = clip + np.random.default_rng(7).normal(0, .004, len(clip))
    elif change == "resample":
        clip = resample_poly(clip, 2, 1)
        rate *= 2
    elif change == "unaligned":
        clip = clip[138:]
    result = recognise(path, fingerprint_audio(clip, rate))
    assert result["status"] == "match"
    assert result["matches"][0]["id"] == "amber"


def test_unrelated_and_silent_are_not_identified(library):
    path, _, _ = library
    for audio in [make_demo(333), np.zeros(SAMPLE_RATE * 5)]:
        result = recognise(path, fingerprint_audio(audio, SAMPLE_RATE))
        assert result["status"] == "no_match"
        assert result["matches"] == []


def test_empty_index(tmp_path):
    path = tmp_path / "missing.sqlite3"
    assert recognise(path, [])["status"] == "empty_index"
    assert not path.exists()


def test_identical_references_are_ambiguous(tmp_path):
    path = tmp_path / "index.sqlite3"
    audio = make_demo(18)
    fingerprints = fingerprint_audio(audio, SAMPLE_RATE)
    for identifier in ("one", "two"):
        register_recording(path, identifier, identifier, "Test", fingerprints)
    result = recognise(path, fingerprint_audio(excerpt(audio), SAMPLE_RATE))
    assert result["status"] == "ambiguous"
    assert len(result["matches"]) == 2


def test_reindex_replaces_landmarks(tmp_path):
    path = tmp_path / "index.sqlite3"
    one, two = make_demo(18), make_demo(89)
    register_recording(path, "one", "One", "Test", fingerprint_audio(one, SAMPLE_RATE))
    register_recording(path, "one", "New title", "Test", fingerprint_audio(two, SAMPLE_RATE))
    assert count_recordings(path) == 1
    assert recognise(path, fingerprint_audio(excerpt(one), SAMPLE_RATE))["status"] == "no_match"
    match = recognise(path, fingerprint_audio(excerpt(two), SAMPLE_RATE))["matches"][0]
    assert match["title"] == "New title"


def test_insufficient_fingerprints_rejected(tmp_path):
    with pytest.raises(ValueError, match="Not enough"):
        register_recording(tmp_path / "index.sqlite3", "one", "One", "Test", [("same", i) for i in range(50)])


@pytest.mark.parametrize("audio", [b"invalid", wav_bytes(np.zeros(SAMPLE_RATE)), wav_bytes(np.zeros(16 * SAMPLE_RATE))])
def test_invalid_wavs(audio):
    with pytest.raises(ValueError):
        read_pcm_wav(audio)


def test_real_recognition_api(library, monkeypatch):
    path, amber, _ = library
    monkeypatch.setenv("CR8_DIG_INDEX", str(path))
    with TestClient(app) as client:
        assert client.get("/recognition/library").json() == {"indexed_recordings": 2}
        response = client.post("/recognition", content=wav_bytes(excerpt(amber)),
                               headers={"Content-Type": "audio/wav"})
        assert response.status_code == 200
        assert response.json()["status"] == "match"
        assert response.json()["matches"][0]["id"] == "amber"
        assert client.post("/recognition", content=b"test").status_code == 415
        assert client.post("/recognition", content=b"bad",
                           headers={"Content-Type": "audio/wav"}).status_code == 422
        assert client.post("/recognition", content=b"0" * (MAX_QUERY_BYTES + 1),
                           headers={"Content-Type": "audio/wav"}).status_code == 413
        cors = client.options("/recognition", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"
        })
        assert cors.status_code == 200
