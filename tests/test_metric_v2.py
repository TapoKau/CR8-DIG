"""V2 model, bounded retrieval and approved reference import regressions."""
import json
import os
import sqlite3
from io import BytesIO
from urllib.parse import urlsplit

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.acoustic_features import SAMPLE_RATE, fingerprint_audio
from src.acoustic_index import count_recordings, recognise
from src.api import app as api
from src.demo_index import make_demo, write_demo
from src.metric_features import patch_descriptor, robust_chroma, patches
from src.metric_runtime import (configured_catalogue, load_model, MODEL_PATH,
                                load_catalogue, SHORTLIST, input_quality)
from src.metric_study import sources, clean_audio, variant, PARTITIONS
from src.reference_import import prepare, reviewed_batch, append_local, merge_catalogues, append_cloud, append_sql


@pytest.fixture(scope="module")
def demo():
    return configured_catalogue({"CR8_DIG_METRIC_DEMO": "1"})


def test_input_quality_is_not_confidence():
    assert input_quality(np.zeros(100, np.float32)) == "quiet"
    assert input_quality(np.ones(100, np.float32)) == "clipped"
    assert input_quality(np.full(100, .1, np.float32)) == "normal"


def test_disjoint_source_partitions():
    groups = [set(s.seed for group in sources(split) for s in group) for split in PARTITIONS]
    assert sum(map(len, groups)) == len(set.union(*groups))


def test_pitch_rotation_invariant_descriptor():
    a = robust_chroma(make_demo(81231)[:3*SAMPLE_RATE], SAMPLE_RATE)
    assert a.shape[1] == 12 and np.isfinite(a).all()
    for rotation in (1, 4, 9):
        np.testing.assert_allclose(patch_descriptor(a), patch_descriptor(np.roll(a, rotation, axis=1)), atol=1e-6)
    embedding, _ = load_model()
    vectors = embedding.encode(patches(a, multiscale=True))
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
    assert vectors.shape[1] == 24


@pytest.mark.parametrize("change", ["nonfinite", "shape", "margin", "version"])
def test_reject_invalid_model(tmp_path, change):
    data = json.loads(MODEL_PATH.read_text())
    if change == "nonfinite":
        data["network"]["w1"][0][0] = float("nan")
    elif change == "shape":
        data["network"]["w2"].pop()
    elif change == "margin":
        data["ranker"]["margin"] = 0
    else:
        data["model_id"] = "incompatible"
    path = tmp_path/"bad-model.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_model(path)


def test_v2_bounded_and_opt_in(demo):
    assert configured_catalogue({}) is None
    with pytest.raises(ValueError):
        configured_catalogue({"CR8_DIG_METRIC_DEMO": "true"})
    with pytest.raises(ValueError):
        configured_catalogue({"CR8_DIG_METRIC_DEMO": "1", "CR8_DIG_METRIC_CATALOG": "bad"})
    assert len(demo.references) == 24
    clip = clean_audio(sources("demo")[0][2])[2*SAMPLE_RATE:8*SAMPLE_RATE]
    refs = demo.retriever.shortlist(robust_chroma(clip, SAMPLE_RATE))
    assert len(refs) == SHORTLIST
    assert demo.identify(np.zeros(6*SAMPLE_RATE, np.float32), SAMPLE_RATE)["candidate"] is None
    assert demo.identify(clip, SAMPLE_RATE)["candidate"]["id"] == sources("demo")[0][2].id


def test_http_boundary(demo, monkeypatch, tmp_path):
    from src.deployment import settings_from_env
    monkeypatch.setenv("CR8_DIG_INDEX", str(tmp_path/"empty.sqlite3"))
    monkeypatch.setattr(api, "SETTINGS", settings_from_env({}))
    monkeypatch.setattr(api, "METRIC_CATALOGUE", None)
    source = sources("demo")[0][2]
    clip = variant(clean_audio(source)[2*SAMPLE_RATE:8*SAMPLE_RATE], "room12", 8243)
    wav = BytesIO()
    write_demo(wav, clip)
    with TestClient(api.app) as client:
        assert client.post("/recognition?mode=metric", content=wav.getvalue(), headers={"Content-Type": "audio/wav"}).status_code == 503
        monkeypatch.setattr(api, "METRIC_CATALOGUE", demo)
        assert client.get("/ready").json()["metric_indexed_recordings"] == 24
        assert client.post("/recognition?mode=metric", content=b"not WAV").status_code == 415
        assert client.post("/recognition?mode=metric", content=b"not WAV", headers={"Content-Type": "audio/wav"}).status_code == 422
        result = client.post("/recognition?mode=metric", content=wav.getvalue(), headers={"Content-Type": "audio/wav"})
        assert result.status_code == 200
        assert result.json()["method"] == "metric_ml"
        assert result.json()["candidate"]["id"] == source.id
        exact = client.post("/recognition", content=wav.getvalue(), headers={"Content-Type": "audio/wav"})
        assert exact.json()["metric_available"] is True


@pytest.fixture
def manifest(tmp_path):
    refs = []
    for i in range(2):
        path = tmp_path/f"{i}.wav"
        write_demo(path, make_demo(81233+i))
        refs.append({"id": f"import-test-{i}", "title": f"Original example {i}", "artist": "CR8 DIG Test",
                     "file": path.name, "rights": {"basis": "original", "indexing_authorized": True,
                                                     "evidence": "Original synthetic unit-test recording."}})
    path = tmp_path/"manifest.json"
    path.write_text(json.dumps({"label": "Test catalogue", "references": refs}))
    return path


def test_prepare_permission_and_atomic_append(tmp_path, manifest):
    directory = tmp_path/"prepared"
    summary = prepare(manifest, directory)
    assert summary["references"] == 2
    assert {p.name for p in directory.iterdir()} == {"batch.json", "metric_catalogue.json"}
    assert "evidence" not in (directory/"metric_catalogue.json").read_text()
    records = reviewed_batch(directory/"batch.json", summary["batch_sha256"])
    cat = load_catalogue(directory/"metric_catalogue.json")
    assert len(cat.references) == 2
    db = tmp_path/"catalogue.sqlite3"
    append_local(db, records)
    assert count_recordings(db) == 2
    assert recognise(db, fingerprint_audio(make_demo(81233)[2*SAMPLE_RATE:8*SAMPLE_RATE], SAMPLE_RATE))["matches"][0]["id"] == "import-test-0"
    # First insert should be rolled back if a later entry violates uniqueness.
    with pytest.raises(sqlite3.IntegrityError):
        append_local(db, [{**records[0], "id": "never-added"}, records[1]])
    assert count_recordings(db) == 2
    with pytest.raises(ValueError):
        reviewed_batch(directory/"batch.json", "0"*64)
    with pytest.raises(ValueError):
        prepare(manifest, directory)
    assert merge_catalogues([directory/"metric_catalogue.json"], tmp_path/"merged.json", "Merged") == 2
    with pytest.raises(ValueError):
        merge_catalogues([directory/"metric_catalogue.json"]*2, tmp_path/"duplicate.json", "Duplicate")


@pytest.mark.parametrize("kind", ["rights", "escape", "duplicate", "unsupported"])
def test_bad_manifest_never_publishes(tmp_path, manifest, kind):
    data = json.loads(manifest.read_text())
    if kind == "rights":
        data["references"][1]["rights"]["indexing_authorized"] = False
    elif kind == "escape":
        data["references"][1]["file"] = "../outside.wav"
    elif kind == "duplicate":
        data["references"][1]["id"] = data["references"][0]["id"]
    else:
        data["references"][1]["rights"]["basis"] = "unknown"
    manifest.write_text(json.dumps(data))
    dest = tmp_path/"invalid"
    with pytest.raises(ValueError):
        prepare(manifest, dest)
    assert not dest.exists()


def test_cloud_append_is_atomic_on_disposable_postgres(tmp_path, manifest):
    url = os.getenv("CR8_DIG_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    target = urlsplit(url)
    if target.hostname not in ("localhost", "127.0.0.1", "::1") or not (
            target.path == "/cr8dig_test" or target.path.startswith("/cr8_")):
        pytest.fail("Refusing non-disposable database")
    import psycopg
    from src.cloud_index import initialise, count_recordings as count_cloud
    initialise(url)
    before = count_cloud(url, admin=True)
    summary = prepare(manifest, tmp_path/"cloud")
    records = reviewed_batch(tmp_path/"cloud/batch.json", summary["batch_sha256"])
    try:
        append_cloud(url, records, test=True)
        assert count_cloud(url, admin=True) == before + 2
        with pytest.raises(psycopg.errors.UniqueViolation):
            append_cloud(url, [{**records[0], "id": "never-added-cloud"}, records[1]], test=True)
        assert count_cloud(url, admin=True) == before + 2
        # The connector-compatible seed also uses a single atomic append.
        seeded = [{**r, "id": "sql-"+r["id"], "title": "Artist's \\ title"} for r in records]
        with psycopg.connect(url) as db:
            result = db.execute(append_sql(seeded)).fetchall()
            assert dict(result) == {r["id"]: len(r["fingerprints"]) for r in seeded}
            assert db.execute("SELECT title FROM cr8dig.recordings WHERE id=%s", (seeded[0]["id"],)).fetchone()[0] == seeded[0]["title"]
            db.rollback()
    finally:
        with psycopg.connect(url) as db:
            db.execute("DELETE FROM cr8dig.recordings WHERE id = ANY(%s)", [[r["id"] for r in records]+["never-added-cloud"]])
