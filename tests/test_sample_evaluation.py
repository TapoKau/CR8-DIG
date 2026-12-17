"""Contracts for the synthetic dataset, transformations and benchmark metrics."""
from copy import deepcopy

import numpy as np
import pytest

from src.acoustic_features import SAMPLE_RATE
from src.evaluate_samples import (
    checked_path, classify, evaluate, make_summary, summarise, validate_manifest,
)
from src.sample_dataset import build_dataset
from src.sample_transforms import TRANSFORMS, rms, transform


def tone(seconds=6, frequency=440):
    time = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return np.asarray(.25 * np.sin(2 * np.pi * frequency * time), dtype=np.float32)


def dominant_frequency(signal):
    # Ignore the edges of phase-vocoder clips; inspect a central second.
    middle = len(signal) // 2
    centre = signal[middle - SAMPLE_RATE // 2:middle + SAMPLE_RATE // 2]
    spectrum = np.abs(np.fft.rfft(centre * np.hanning(len(centre))))
    return np.fft.rfftfreq(len(centre), 1 / SAMPLE_RATE)[np.argmax(spectrum)]


@pytest.mark.parametrize("name,expected_pitch,duration_multiplier", [
    ("speed_up", 440 * 1.15, 1 / 1.15),
    ("slow_down", 440 * .85, 1 / .85),
    ("pitch_up", 440 * 2 ** (3 / 12), 1),
    ("pitch_down", 440 * 2 ** (-3 / 12), 1),
    ("stretch_fast", 440, 1 / 1.15),
    ("stretch_slow", 440, 1 / .85),
])
def test_independent_and_coupled_transformations(name, expected_pitch, duration_multiplier):
    audio = tone()
    changed = transform(audio, name)
    assert len(changed) / len(audio) == pytest.approx(duration_multiplier, abs=.001)
    assert dominant_frequency(changed) == pytest.approx(expected_pitch, abs=5)


def test_gain_noise_and_stochastic_repeatability():
    audio = tone()
    np.testing.assert_allclose(transform(audio, "quiet"), audio * .25)
    first = transform(audio, "noise_20db", seed=13)
    second = transform(audio, "noise_20db", seed=13)
    np.testing.assert_array_equal(first, second)
    assert not np.array_equal(first, transform(audio, "noise_20db", seed=14))
    measured = 20 * np.log10(rms(audio) / rms(first - audio))
    assert measured == pytest.approx(20, abs=.1)


def test_chop_and_loop_preserve_label_but_rearrange_audio():
    audio = np.repeat(np.array([.1, .2, .3], dtype=np.float32), SAMPLE_RATE * 2)
    chopped = transform(audio, "chopped")
    np.testing.assert_array_equal(chopped, np.concatenate(
        (audio[4 * SAMPLE_RATE:], audio[:4 * SAMPLE_RATE])))
    np.testing.assert_array_equal(transform(audio, "looped"), np.tile(audio[:2 * SAMPLE_RATE], 3))


def test_transforms_do_not_mutate_inputs_and_produce_finite_bounded_audio():
    audio = tone()
    before = audio.copy()
    for name in TRANSFORMS:
        output = transform(audio, name, seed=3)
        np.testing.assert_array_equal(audio, before)
        assert output.dtype == np.float32 and output.ndim == 1
        assert np.isfinite(output).all() and np.abs(output).max() <= .981
        assert 3 <= len(output) / SAMPLE_RATE <= 15


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    root = tmp_path_factory.mktemp("sample-dataset")
    manifest = build_dataset(root, variants=("clean", "quiet"))
    return root, manifest


def test_dataset_contains_disjoint_sources_and_negative_controls(dataset):
    _, manifest = dataset
    validate_manifest(manifest)
    assert len(manifest["references"]) == 8
    ref_ids = {ref["id"] for ref in manifest["references"]}
    development = {query["source_seed"] for query in manifest["queries"]
                   if query["split"] == "development" and query["source_seed"] is not None}
    evaluation = {query["source_seed"] for query in manifest["queries"]
                  if query["split"] == "evaluation" and query["source_seed"] is not None}
    assert development.isdisjoint(evaluation)
    assert all(query["expected_recording_id"] in ref_ids
               for query in manifest["queries"] if query["expected_recording_id"])
    for split in ("development", "evaluation"):
        controls = {query["transform"] for query in manifest["queries"]
                    if query["split"] == split and query["expected_recording_id"] is None}
        assert {"silence", "white_noise", "clean"} <= controls


def test_manifest_rejects_cross_split_source_seed(dataset):
    _, manifest = dataset
    modified = deepcopy(manifest)
    reference = next(ref for ref in modified["references"] if ref["split"] == "development")
    leaked = next(ref for ref in modified["references"] if ref["split"] == "evaluation")
    leaked["source_seed"] = reference["source_seed"]
    with pytest.raises(ValueError, match="split|source seed"):
        validate_manifest(modified)


def test_manifest_rejects_unknown_that_is_actually_indexed(dataset):
    _, manifest = dataset
    modified = deepcopy(manifest)
    query = next(query for query in modified["queries"] if query["expected_recording_id"] is None)
    ref = next(ref for ref in modified["references"] if ref["split"] == query["split"])
    query["source_seed"] = ref["source_seed"]
    with pytest.raises(ValueError, match="Unknown query uses an indexed source"):
        validate_manifest(modified)


def test_manifest_rejects_cross_split_label(dataset):
    _, manifest = dataset
    modified = deepcopy(manifest)
    query = next(query for query in modified["queries"]
                 if query["split"] == "evaluation" and query["expected_recording_id"] is not None)
    reference = next(ref for ref in modified["references"] if ref["split"] == "development")
    query["expected_recording_id"] = reference["id"]
    with pytest.raises(ValueError, match="invalid or cross-split"):
        validate_manifest(modified)


def test_checksum_validation(dataset, tmp_path):
    root, manifest = dataset
    entry = manifest["references"][0]
    assert checked_path(root, entry).is_file()
    tampered = tmp_path / "tampered.wav"
    tampered.write_bytes(b"not an original WAV")
    with pytest.raises(ValueError, match="checksum mismatch"):
        checked_path(tmp_path, {**entry, "path": tampered.name})
    with pytest.raises(ValueError, match="out-of-dataset"):
        checked_path(tmp_path, {**entry, "path": str(checked_path(root, entry))})


def test_metrics_do_not_count_ambiguous_candidate_as_identification():
    query = {"id": "q", "split": "evaluation", "source_id": "s", "transform": "clean",
             "expected_recording_id": "s"}
    base = {"query_fingerprints": 30, "matches": [{"id": "s", "matching_fingerprints": 20}]}
    correct = classify(query, {**base, "status": "match"})
    ambiguous = classify(query, {**base, "status": "ambiguous"})
    false_accept = classify({**query, "expected_recording_id": None}, {**base, "status": "match"})
    rejected = classify({**query, "expected_recording_id": None},
                        {**base, "status": "no_match", "matches": []})
    wrong = classify({**query, "expected_recording_id": "other"}, {**base, "status": "match"})
    counts = summarise([correct, ambiguous, false_accept, rejected, wrong])
    assert counts["correct_matches"] == 1
    assert counts["known"] == 3 and counts["top1_accuracy"] == pytest.approx(1 / 3)
    assert counts["known_inconclusive"] == 1 and counts["wrong_matches"] == 1
    assert counts["candidate_recall_at_3"] == pytest.approx(2 / 3)
    assert counts["false_accept_rate"] == .5


def test_real_engine_benchmark_uses_only_chosen_split(dataset):
    root, _ = dataset
    manifest, rows = evaluate(root, ("evaluation",))
    assert {row["split"] for row in rows} == {"evaluation"}
    assert len(rows) == 22  # 16 known + 4 unrelated + 2 controls
    assert all(candidate.startswith("evaluation-reference-")
               for row in rows for candidate in row["candidate_ids"])
    summary = make_summary(manifest, rows)["splits"]["evaluation"]
    assert summary["references"] == 4
    assert summary["overall"]["known"] == 16 and summary["overall"]["unknown"] == 6
    assert summary["by_transform"]["clean"]["correct_matches"] == 8
