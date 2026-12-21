"""Focused checks for feature invariance and experimental leakage controls."""
from copy import deepcopy
import numpy as np
import pytest

from src.acoustic_features import SAMPLE_RATE
from src.ml_features import alignment, chroma, pair_features, FEATURE_NAMES
from src.ml_experiment import assert_disjoint, calibrate, fit_ranker, rank, metrics
from src.sample_dataset import build_dataset
from src.evaluate_samples import validate_manifest


def test_chroma_tone_and_silence():
    time = np.arange(SAMPLE_RATE * 3) / SAMPLE_RATE
    c = chroma(np.sin(2*np.pi*440*time), SAMPLE_RATE)
    assert c.shape[1] == 12
    assert c.mean(axis=0).argmax() == 9  # A is pitch class 9 (C=0).
    silence = chroma(np.zeros_like(time), SAMPLE_RATE)
    assert np.all(silence == 0)
    np.testing.assert_array_equal(pair_features(c, silence), np.zeros(len(FEATURE_NAMES)))


def test_alignment_of_transposed_time_excerpt():
    rng = np.random.default_rng(18)
    reference = np.eye(12, dtype=np.float32)[rng.integers(0, 12, 120)]
    query = np.roll(reference[22:82], shift=4, axis=1)
    best, contrast = alignment(reference, query)
    assert best == pytest.approx(1.0)
    assert contrast > .5


def test_ranker_learns_pair_evidence_and_rejects_unknown():
    # Small interpretable artificial matrix: fitting is real sklearn, not a mock.
    high, low = np.ones(len(FEATURE_NAMES)), np.zeros(len(FEATURE_NAMES))
    examples = [
        {"query_id": "q1", "expected": "a", "ids": ["a", "b"],
         "features": np.array([high, low]), "transform": "clean", "processing_ms": 1},
        {"query_id": "q2", "expected": "b", "ids": ["a", "b"],
         "features": np.array([low, high]), "transform": "pitch_up", "processing_ms": 1},
        {"query_id": "q3", "expected": None, "ids": ["a", "b"],
         "features": np.array([low, low]), "transform": "unknown", "processing_ms": 1},
    ]
    model = fit_ranker(examples)
    rows = rank(model, examples)
    threshold, margin = calibrate(rows)
    result = metrics(rows, threshold, margin)
    assert result["correct"] == 2
    assert result["correct_rejections"] == 1
    assert result["false_accepts"] == 0


def test_manifest_disjointness_and_single_split(tmp_path):
    first = build_dataset(tmp_path / "train", variants=("clean",), sources={
        "development": {"reference": [51, 53], "unknown": [59]}},
        control_seeds={"development": 61})
    final = build_dataset(tmp_path / "test", variants=("clean",), sources={
        "evaluation": {"reference": [71, 73], "unknown": [79]}},
        control_seeds={"evaluation": 83})
    validate_manifest(first, required_splits=("development",))
    validate_manifest(final, required_splits=("evaluation",))
    assert_disjoint(first, final)
    with pytest.raises(ValueError, match="source seed"):
        assert_disjoint(first, deepcopy(first))


def test_disjoint_source_seed_required_during_generation(tmp_path):
    with pytest.raises(ValueError, match="disjoint"):
        build_dataset(tmp_path, variants=("clean",), sources={
            "development": {"reference": [42], "unknown": [42]}},
            control_seeds={"development": 43})
