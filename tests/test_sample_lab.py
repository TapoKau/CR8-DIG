"""Fresh-source fixture, frozen ML startup and append-only PostgreSQL seed."""
import os
from urllib.parse import urlsplit

import numpy as np
import pytest

from src.acoustic_features import SAMPLE_RATE, fingerprint_audio, read_pcm_wav
from src.acoustic_index import count_recordings, recognise
from src.demo_index import make_demo
from src.ml_runtime import configured_catalogue, load_catalogue
from src.sample_lab import (SOURCES, UNKNOWN, build_lab, cloud_seed_sql, outcome,
                            render, source_fingerprints, room_effect)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    root = tmp_path_factory.mktemp("sample-lab")
    index, catalogue = build_lab(root)
    return root, index, load_catalogue(catalogue)


def test_original_references_are_distinct_and_preserve_existing_index():
    assert len({s.id for s in SOURCES + UNKNOWN}) == 12
    assert len({s.seed for s in SOURCES + UNKNOWN}) == 12
    np.testing.assert_array_equal(render(SOURCES[0]), make_demo(18))
    np.testing.assert_array_equal(render(SOURCES[1]), make_demo(89))
    for source in SOURCES[2:]:
        audio = render(source)
        assert audio.shape == (18 * SAMPLE_RATE,)
        assert np.isfinite(audio).all()
        np.testing.assert_array_equal(audio, render(source))
        assert len(source_fingerprints(source)) > 20


def test_lab_and_transformed_regression(lab):
    root, index, catalogue = lab
    assert count_recordings(index) == len(catalogue.references) == 8
    assert [r.id for r in catalogue.references] == [s.id for s in SOURCES]
    clean, rate = read_pcm_wav(root / "clips/jade_clean.wav")
    assert recognise(index, fingerprint_audio(clean, rate))["matches"][0]["id"] == "cr8-lab-jade"
    sped, rate = read_pcm_wav(root / "clips/jade_speed_up.wav")
    assert recognise(index, fingerprint_audio(sped, rate))["status"] != "match"
    candidate = catalogue.identify(sped, rate)
    assert candidate["candidate"]["id"] == "cr8-lab-jade"
    assert catalogue.identify(*read_pcm_wav(root / "clips/unknown.wav"))["status"] == "inconclusive"


def test_channel_variant_is_deterministic_and_not_identical():
    clip = render(SOURCES[2])[:6 * SAMPLE_RATE]
    a = room_effect(clip, 1)
    assert a.shape == clip.shape and np.isfinite(a).all()
    np.testing.assert_array_equal(a, room_effect(clip, 1))
    assert not np.array_equal(a, clip)


def test_opt_in_startup_never_changes_model(lab):
    root, _, catalogue = lab
    assert configured_catalogue({}) is None
    with pytest.raises(ValueError):
        configured_catalogue({"CR8_DIG_ML_DEMO": "yes"})
    with pytest.raises(ValueError):
        configured_catalogue({"CR8_DIG_ML_DEMO": "1", "CR8_DIG_ML_CATALOG": "path"})
    preview = configured_catalogue({"CR8_DIG_ML_DEMO": "1"})
    assert [ref.id for ref in preview.references] == [ref.id for ref in catalogue.references]
    np.testing.assert_array_equal(preview.ranker.weights, catalogue.ranker.weights)
    for x, y in zip(preview.references, catalogue.references):
        np.testing.assert_array_equal(x.frames, y.frames)


def test_outcome_separates_miss_from_wrong():
    assert outcome("a", "a") == "correct"
    assert outcome("a", "b") == "wrong"
    assert outcome("a", None) == "inconclusive"
    assert outcome(None, None) == "rejected"
    assert outcome(None, "a") == "false_accept"


def test_seed_sql_appends_atomically_to_disposable_postgres():
    url = os.environ.get("CR8_DIG_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    target = urlsplit(url)
    if target.hostname not in ("localhost", "127.0.0.1", "::1") or not (
            target.path.startswith("/cr8_") or target.path == "/cr8dig_test"):
        pytest.fail("Refusing non-disposable database")
    import psycopg
    from src import cloud_index
    cloud_index.initialise(url)
    expected = {s.id: len(source_fingerprints(s)) for s in SOURCES[2:]}
    with psycopg.connect(url) as db:
        before = db.execute("SELECT count(*) FROM cr8dig.recordings").fetchone()[0]
        statement = cloud_seed_sql()
        rows = db.execute(statement).fetchall()
        assert dict(rows) == expected
        assert db.execute("SELECT count(*) FROM cr8dig.recordings").fetchone()[0] == before + 6
        # An accidental re-run must fail rather than updating or deleting anything.
        with pytest.raises(psycopg.errors.UniqueViolation):
            with db.transaction():
                db.execute(statement)
        assert db.execute("SELECT count(*) FROM cr8dig.recordings").fetchone()[0] == before + 6
        assert dict(db.execute("SELECT recording_id, count(*) FROM cr8dig.fingerprints "
                               "WHERE recording_id = ANY(%s) GROUP BY recording_id",
                               (list(expected),)).fetchall()) == expected
        db.rollback()
