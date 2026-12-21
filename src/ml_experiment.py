"""Train and evaluate an offline supervised candidate ranker.

Prior development sources train the model, prior evaluation sources calibrate
rejection, and previously unused source seeds supply the final synthetic test.
This does not replace the exact matcher or load executable pickles.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import sklearn
from time import perf_counter

from src.acoustic_features import read_pcm_wav, MAX_REFERENCE_SECONDS
from src.evaluate_samples import validate_manifest, checked_path, evaluate, summarise
from src.ml_features import chroma, pair_features, FEATURE_NAMES, FFT, HOP, TIME_POOL, TEMPO_FACTORS
from src.sample_dataset import DEFAULT_DATASET, build_dataset, digest
from src.ml_runtime import MODEL_ID

HOLDOUT = DEFAULT_DATASET.parent / "ml-holdout-v1"
# Reserved before training or threshold fitting. Source-disjoint from prior data.
HOLDOUT_SOURCES = {
    "evaluation": {"reference": [307, 311, 313, 317], "unknown": [331, 337]},
}


def load_manifest(root, required_splits=("development", "evaluation")):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    validate_manifest(manifest, required_splits=required_splits)
    return manifest


def assert_disjoint(first, second):
    def seeds(manifest):
        return {e["source_seed"] for e in manifest["references"] + manifest["queries"]
                if e["source_seed"] is not None}
    if seeds(first) & seeds(second):
        raise ValueError("Training/calibration and holdout share a source seed.")
    # Check exact original waveform hashes too, not only manifest labels.
    if {r["sha256"] for r in first["references"]} & {r["sha256"] for r in second["references"]}:
        raise ValueError("A reference waveform appears in both experiments.")


def examples(root, manifest, split):
    refs = {}
    for ref in manifest["references"]:
        if ref["split"] == split:
            audio, rate = read_pcm_wav(checked_path(root, ref), MAX_REFERENCE_SECONDS)
            refs[ref["id"]] = chroma(audio, rate)
    if len(refs) < 2:
        raise ValueError("Retrieval must compare at least two references.")
    for query in manifest["queries"]:
        if query["split"] != split:
            continue
        audio, rate = read_pcm_wav(checked_path(root, query))
        start = perf_counter()
        features = chroma(audio, rate)
        matrix = np.stack([pair_features(ref, features) for ref in refs.values()])
        yield {"query_id": query["id"], "expected": query["expected_recording_id"],
               "transform": query["transform"], "ids": list(refs), "features": matrix,
               "processing_ms": round((perf_counter() - start)*1000, 2)}


def fit_ranker(train):
    X = np.concatenate([e["features"] for e in train])
    y = np.concatenate([[int(id_ == e["expected"]) for id_ in e["ids"]] for e in train])
    # Standardization is fitted exclusively on training pairs. Balanced weights
    # prevent the three-or-more negative candidates per query dominating loss.
    model = make_pipeline(StandardScaler(), LogisticRegression(
        class_weight="balanced", solver="lbfgs", max_iter=500, random_state=0))
    model.fit(X, y)
    return model


def rank(model, examples_):
    rows = []
    for entry in examples_:
        scores = model.decision_function(entry["features"])
        order = np.argsort(-scores, kind="stable")
        rows.append({"query_id": entry["query_id"], "expected": entry["expected"],
                     "transform": entry["transform"], "prediction": entry["ids"][order[0]],
                     "score": float(scores[order[0]]),
                     "margin": float(scores[order[0]] - scores[order[1]]),
                     "processing_ms": entry["processing_ms"]})
    return rows


def metrics(rows, threshold, margin):
    counts = dict(known=0, unknown=0, correct=0, wrong=0, missed=0, false_accepts=0,
                  correct_rejections=0)
    for row in rows:
        accepted = row["score"] >= threshold and row["margin"] >= margin
        if row["expected"] is None:
            counts["unknown"] += 1
            counts["false_accepts" if accepted else "correct_rejections"] += 1
        else:
            counts["known"] += 1
            counts["correct" if accepted and row["prediction"] == row["expected"] else
                   "wrong" if accepted else "missed"] += 1
    counts["top1_accuracy"] = counts["correct"] / max(counts["known"], 1)
    counts["false_accept_rate"] = counts["false_accepts"] / max(counts["unknown"], 1)
    return counts


def calibrate(rows):
    """Choose rejection thresholds on calibration only, optimizing recall under
    zero accepted wrong/unknown matches on this small calibration set."""
    if not rows or not any(r["expected"] is None for r in rows):
        raise ValueError("Calibration needs out-of-library negative controls.")
    thresholds = sorted({r["score"] for r in rows} | {max(r["score"] for r in rows)+1})
    margins = sorted({r["margin"] for r in rows} | {0.0})
    best = None
    for threshold in thresholds:
        for margin in margins:
            result = metrics(rows, threshold, margin)
            if result["false_accepts"] or result["wrong"]:
                continue
            # Tie-break toward a larger separation margin and score threshold.
            rank_ = (result["correct"], margin, threshold)
            if best is None or rank_ > best[0]:
                best = (rank_, threshold, margin)
    return best[1], best[2]


def export_model(report):
    """Export the numeric, versioned inference contract, not a Python object."""
    keys = ("feature_names", "fft", "hop", "pool", "tempo_factors", "training_pairs",
            "train_and_calibration_manifest_sha256", "holdout_manifest_sha256",
            "rejection", "model_parameters", "versions")
    return {"schema_version": 1, "model_id": MODEL_ID, **{key: report[key] for key in keys}}


def run(dataset, holdout, output):
    if dataset.resolve() == holdout.resolve():
        raise ValueError("Holdout must be stored separately.")
    if not (dataset / "manifest.json").is_file():
        build_dataset(dataset)
    original = load_manifest(dataset)
    if not (holdout / "manifest.json").is_file():
        build_dataset(holdout, sources=HOLDOUT_SOURCES, control_seeds={"evaluation": 347})
    final = load_manifest(holdout, required_splits=("evaluation",))
    assert_disjoint(original, final)
    # The holdout manifest was read only for the leakage check. Fit and freeze
    # before scoring holdout audio; never select thresholds from its outcomes.
    train = list(examples(dataset, original, "development"))
    model = fit_ranker(train)
    calibration = rank(model, examples(dataset, original, "evaluation"))
    threshold, margin = calibrate(calibration)
    holdout_rows = rank(model, examples(holdout, final, "evaluation"))
    _, baseline = evaluate(holdout, splits=("evaluation",))
    scaler, classifier = model.steps[0][1], model.steps[1][1]
    report = {
        "method": "logistic regression on chroma/time alignment candidate features",
        "purpose": "offline research, not the public recognition endpoint",
        "versions": {"sklearn": sklearn.__version__, "numpy": np.__version__},
        "feature_names": FEATURE_NAMES, "fft": FFT, "hop": HOP, "pool": TIME_POOL,
        "tempo_factors": TEMPO_FACTORS,
        "training_pairs": int(sum(len(entry["ids"]) for entry in train)),
        "train_and_calibration_manifest_sha256": digest(dataset / "manifest.json"),
        "holdout_manifest_sha256": digest(holdout / "manifest.json"),
        "rejection": {"score": threshold, "margin": margin},
        "calibration": metrics(calibration, threshold, margin),
        "holdout": metrics(holdout_rows, threshold, margin),
        "holdout_by_transform": {
            name: metrics([r for r in holdout_rows if r["transform"] == name and r["expected"] is not None],
                          threshold, margin) for name in final["transforms"]},
        "exact_fingerprint_holdout": summarise(baseline),
        "median_feature_ms": float(np.median([r["processing_ms"] for r in holdout_rows])),
        # Plain numeric parameters, no unsafe pickle/joblib deserialization.
        "model_parameters": {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
                             "coefficients": classifier.coef_[0].tolist(),
                             "intercept": float(classifier.intercept_[0])},
        "limitations": [
            "Tiny synthetic reference library; no real songs or microphone conditions.",
            "Previous evaluation split was intentionally repurposed as calibration.",
            "All musical sources and noise seeds are disjoint; silence is a deterministic control.",
            "No learned score is a calibrated confidence probability.",
            "Do not tune to this holdout; use fresh sources for the next experiment.",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "model.json").write_text(json.dumps(export_model(report), indent=2) + "\n")
    (output / "predictions.json").write_text(json.dumps(holdout_rows, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in
                      ("training_pairs", "calibration", "holdout", "exact_fingerprint_holdout",
                       "median_feature_ms")}, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--holdout", type=Path, default=HOLDOUT)
    parser.add_argument("--output", type=Path, default=HOLDOUT / "ranker")
    args = parser.parse_args()
    run(args.dataset, args.holdout, args.output)
