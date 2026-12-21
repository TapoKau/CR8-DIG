"""Integration of the frozen model, offline catalogue and actual HTTP boundary."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from src.acoustic_features import SAMPLE_RATE, MAX_QUERY_BYTES, read_pcm_wav, fingerprint_audio
from src.acoustic_index import recognise
from src.api import app as api
from src.ml_catalog import demo, build_catalogue
from src.ml_runtime import (load_ranker, load_catalogue, MAX_CATALOG_BYTES,
                            MAX_FRAMES, MODEL_PATH, FEATURE_NAMES)


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory):
    root = tmp_path_factory.mktemp("ml-demo")
    path = demo(root)
    return root, path, load_catalogue(path)


def test_frozen_inference_matches_sklearn():
    ranker = load_ranker()
    # Reconstruct only the published, trained coefficient vectors in sklearn.
    # This checks the deployment equation independently of our numpy code.
    scaler = StandardScaler()
    scaler.mean_, scaler.scale_ = ranker.mean, ranker.scale
    scaler.n_features_in_ = len(FEATURE_NAMES)
    classifier = LogisticRegression()
    classifier.coef_ = ranker.weights[np.newaxis]
    classifier.intercept_ = np.array([ranker.intercept])
    classifier.classes_ = np.array([0, 1])
    classifier.n_features_in_ = len(FEATURE_NAMES)
    features = np.random.default_rng(193).uniform(0, 1, (64, len(FEATURE_NAMES)))
    np.testing.assert_allclose(ranker.scores(features),
                               classifier.decision_function(scaler.transform(features)),
                               rtol=1e-12, atol=1e-12)


@pytest.mark.parametrize("change", ["feature_names", "schema_version", "scale", "margin", "nonfinite"])
def test_corrupt_model_rejected(tmp_path, change):
    model = json.loads(MODEL_PATH.read_text())
    if change == "feature_names":
        model[change].reverse()
    elif change == "schema_version":
        model[change] = 3
    elif change == "scale":
        model["model_parameters"]["scale"][0] = 0
    elif change == "margin":
        model["rejection"]["margin"] = 0
    elif change == "nonfinite":
        model["model_parameters"]["coefficients"][0] = float("nan")
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model))
    with pytest.raises(ValueError):
        load_ranker(path)


@pytest.mark.parametrize("change", ["duplicate", "count", "frames", "dimension", "nonfinite", "norm"])
def test_invalid_catalogue_rejected(artifacts, tmp_path, change):
    _, source, _ = artifacts
    data = json.loads(source.read_text())
    if change == "duplicate":
        data["references"][1]["id"] = data["references"][0]["id"]
    elif change == "count":
        data["references"] = data["references"][:1]
    elif change == "frames":
        data["references"][0]["chroma"] = [[0] * 12] * (MAX_FRAMES + 1)
    elif change == "dimension":
        data["references"][0]["chroma"][0].append(0)
    elif change == "nonfinite":
        data["references"][0]["chroma"][0][0] = float("inf")
    else:
        data["references"][0]["chroma"][0] = [1] * 12
    path = tmp_path / "rejected.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_catalogue(path)


def test_oversize_artifact_rejected(tmp_path):
    path = tmp_path / "oversize.json"
    path.write_bytes(b" " * (MAX_CATALOG_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        load_catalogue(path)


def test_catalogue_build_does_not_overwrite_on_invalid_manifest(artifacts, tmp_path):
    root, path, _ = artifacts
    manifest = json.loads((root / "manifest.json").read_text())
    manifest["references"][0]["file"] = "../escape.wav"
    source = tmp_path / "manifest.json"
    source.write_text(json.dumps(manifest))
    destination = tmp_path / "catalogue.json"
    destination.write_bytes(path.read_bytes())
    before = destination.read_bytes()
    with pytest.raises(ValueError):
        build_catalogue(source, destination)
    assert destination.read_bytes() == before


def test_transformed_candidate_unknown_and_silence(artifacts):
    root, _, catalogue = artifacts
    candidate = catalogue.identify(*read_pcm_wav(root / "copper_sped_up.wav"))
    assert candidate["status"] == "candidate"
    assert candidate["candidate"]["id"] == "ml-demo-307"
    assert "offset_seconds" not in candidate["candidate"]
    assert "matching_fingerprints" not in candidate["candidate"]
    unknown = catalogue.identify(*read_pcm_wav(root / "outside_catalogue.wav"))
    assert unknown["status"] == "inconclusive" and unknown["candidate"] is None
    silence = catalogue.identify(np.zeros(SAMPLE_RATE * 5, dtype=np.float32), SAMPLE_RATE)
    assert silence["status"] == "inconclusive" and silence["candidate"] is None


def test_same_catalogue_baseline_comparison(artifacts):
    root, _, catalogue = artifacts
    audio, rate = read_pcm_wav(root / "copper_clean.wav")
    exact = recognise(root / "fingerprints.sqlite3", fingerprint_audio(audio, rate))
    assert exact["status"] == "match" and exact["matches"][0]["id"] == "ml-demo-307"
    audio, rate = read_pcm_wav(root / "copper_sped_up.wav")
    exact = recognise(root / "fingerprints.sqlite3", fingerprint_audio(audio, rate))
    assert exact["status"] == "no_match"
    assert catalogue.identify(audio, rate)["candidate"]["id"] == "ml-demo-307"


def test_equal_candidate_evidence_requires_abstention(artifacts):
    from dataclasses import replace
    root, _, catalogue = artifacts
    duplicate = replace(catalogue.references[0], id="duplicate")
    tied = replace(catalogue, references=(catalogue.references[0], duplicate))
    result = tied.identify(*read_pcm_wav(root / "copper_sped_up.wav"))
    assert result["status"] == "inconclusive" and result["candidate"] is None


def test_api_mode_is_opt_in_and_keeps_body_limits(artifacts, monkeypatch, tmp_path):
    root, _, catalogue = artifacts
    monkeypatch.setenv("CR8_DIG_INDEX", str(tmp_path / "no-exact-index.sqlite"))
    monkeypatch.setattr(api, "ML_CATALOGUE", catalogue)
    wav = (root / "copper_sped_up.wav").read_bytes()
    headers = {"Content-Type": "audio/wav"}
    with TestClient(api.app) as client:
        exact = client.post("/recognition", headers=headers, content=wav)
        assert exact.status_code == 200
        assert exact.json()["status"] == "empty_index"
        assert exact.json()["experimental_available"] is True
        url = "/recognition?mode=experimental"
        response = client.post(url, headers=headers, content=wav)
        assert response.status_code == 200
        result = response.json()
        assert result["method"] == "experimental_ml"
        assert result["candidate"]["id"] == "ml-demo-307"
        assert "matches" not in result and "query_fingerprints" not in result
        assert response.headers["cache-control"] == "no-store"
        assert client.post(url, headers=headers, content=b"bad").status_code == 422
        assert client.post(url, headers=headers, content=b"x" * (MAX_QUERY_BYTES + 1)).status_code == 413
        assert client.post(url, content=wav).status_code == 415
        assert client.post("/recognition?mode=bogus", headers=headers, content=wav).status_code == 422
        monkeypatch.setattr(api, "ML_CATALOGUE", None)
        assert client.post(url, headers=headers, content=wav).status_code == 503


def test_experimental_mode_shares_rate_limit_and_recognition_slot(artifacts, monkeypatch):
    _, _, catalogue = artifacts
    monkeypatch.setattr(api, "ML_CATALOGUE", catalogue)
    url = "/recognition?mode=experimental"
    headers = {"Content-Type": "audio/wav"}
    calls = []
    def blocked(settings, scope, limit):
        calls.append((scope, limit))
        return False
    monkeypatch.setattr(api.reference_store, "budget", blocked)
    with TestClient(api.app) as client:
        assert client.post(url, headers=headers, content=b"bad").status_code == 429
        assert calls == [("recognition", api.SETTINGS.recognition_limit)]
        assert api.RECOGNITION_SLOT.acquire(blocking=False)
        try:
            assert client.post(url, headers=headers, content=b"bad").status_code == 429
        finally:
            api.RECOGNITION_SLOT.release()
