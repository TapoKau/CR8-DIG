"""Offline experimental guard for V2.1, using new source-disjoint audio.

This is a research command, not a live route or a replacement for V2.1.
The full-clip model remains frozen. All clips are original synthetic signals.
The temporal policy is specified before evaluating the new split; it must not
be tuned against the results then presented as independent validation.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from src.acoustic_features import SAMPLE_RATE
from src.metric_features import robust_chroma
from src.metric_runtime import MODEL_PATH, Retriever, load_model
from src.metric_study import PARTITIONS, RECIPES, VARIANTS, clean_audio, refs_for, variant
from src.sample_lab import LabSource, quantized
from src.sample_transforms import mix_at_snr, percussion

# New reserved seeds: never used by the V2/2.1 training, calibration, demos,
# scaling study or previous holdouts. Every control source is unindexed.
SEED = 28000
KNOWN = 32
UNKNOWN = 64
WINDOW_SCORE_FLOOR = 0.0
WINDOW_MARGIN_FLOOR = 1.0
MIN_WINDOW_FRAMES = 24  # about 2.23 seconds of pooled chroma
DEFAULT_OUTPUT = Path(".cr8dig/metric-consensus")


def sources():
    group = [LabSource(f"cr8-consensus-{i:03d}", f"Consensus {i+1:03d}",
                       SEED+i, RECIPES[i % len(RECIPES)])
             for i in range(KNOWN+UNKNOWN)]
    occupied = {seed for first, known, unknown in PARTITIONS.values()
                for seed in range(first, first+known+unknown)}
    if occupied.intersection(x.seed for x in group):
        raise ValueError("Study source partition overlaps earlier model development.")
    return group[:KNOWN], group[KNOWN:]


def top_evidence(retriever, ranker, frames):
    """Best available candidate and runner-up separation, not a probability."""
    if not len(frames) or not np.any(frames):
        return None
    ids, features = retriever.features(frames)
    if len(ids) < 2:
        return None
    scores = ranker.scores(features)
    order = np.argsort(-scores, kind="stable")
    a, b = order[:2]
    return {"id": ids[a], "score": float(scores[a]),
            "margin": float(scores[a]-scores[b])}


def passes(evidence, threshold, margin):
    return (evidence is not None and evidence["score"] >= threshold
            and evidence["margin"] >= margin)


def corroborates(evidence, candidate):
    return (passes(evidence, WINDOW_SCORE_FLOOR, WINDOW_MARGIN_FLOOR)
            and evidence["id"] == candidate)


def evaluate_clip(retriever, ranker, clip):
    """Only candidates from the existing gate may receive extra evidence.

    The two halves share the same fixed feature engine and reference library.
    Agreement is corroboration, not statistically independent proof: loops
    may repeat identical audio. A disagreement is an inconclusive result.
    """
    start = perf_counter()
    frames = robust_chroma(clip, SAMPLE_RATE)
    whole = top_evidence(retriever, ranker, frames)
    base_ms = (perf_counter()-start)*1000
    baseline = whole["id"] if passes(whole, ranker.threshold, ranker.margin) else None
    halves = []
    if baseline is not None:
        # Avoid pretending a tiny tail or padded clip is a meaningful window.
        pieces = np.array_split(frames, 2)
        if all(len(piece) >= MIN_WINDOW_FRAMES for piece in pieces):
            halves = [top_evidence(retriever, ranker, piece) for piece in pieces]
    votes = sum(corroborates(half, baseline) for half in halves)
    # Predeclared comparison: one supporting half vs two supporting halves.
    # Neither can promote a rejected baseline or invent a different candidate.
    return {"baseline": baseline, "one_window": baseline if votes >= 1 else None,
            "two_windows": baseline if votes == 2 else None,
            "whole_evidence": whole, "half_evidence": halves, "votes": votes,
            "baseline_ms": base_ms, "total_ms": (perf_counter()-start)*1000}


def examples(known, unknown):
    # Use a balanced set of offsets across source identities, including the
    # difficult looped/chopped and room-channel transformations.
    unknown_clips = []
    for index, source in enumerate((*known, *unknown)):
        start = 2 if index % 2 == 0 else 7
        source_audio = clean_audio(source)
        clip = source_audio[start*SAMPLE_RATE:(start+6)*SAMPLE_RATE]
        expected = source.id if index < len(known) else None
        if expected is None:
            unknown_clips.append(clip)
        for j, name in enumerate(VARIANTS):
            audio = variant(clip, name, source.seed*1000+start*20+j)
            yield expected, name, f"{source.id}-{name}", quantized(audio)
    # Additional compound negatives: two out-of-library recordings overlaid
    # at equal RMS. Neither source is present in the reference library.
    for i in range(0, len(unknown_clips), 2):
        audio = mix_at_snr(unknown_clips[i], unknown_clips[i+1], 0)
        audio = audio/max(1., np.max(np.abs(audio))/.98)
        yield None, "unknown_mix", f"unknown-mix-{i//2}", quantized(audio)
    rng = np.random.default_rng(SEED+982)
    n = 6*SAMPLE_RATE
    for name, audio in (("silence", np.zeros(n)),
                        ("noise", rng.normal(0, .04, n)),
                        ("percussion", .04*percussion(n, SAMPLE_RATE, rng)),
                        ("tone", .08*np.sin(2*np.pi*313*np.arange(n)/SAMPLE_RATE))):
        yield None, name, f"control-{name}", quantized(audio)


def counts(rows, policy):
    result = dict(known=0, unknown=0, correct=0, missed=0, wrong=0,
                  false_accepts=0, correct_rejections=0)
    for row in rows:
        expected, predicted = row["expected"], row[policy]
        if expected is None:
            result["unknown"] += 1
            result["false_accepts" if predicted is not None else "correct_rejections"] += 1
        else:
            result["known"] += 1
            result["missed" if predicted is None else
                   "correct" if expected == predicted else "wrong"] += 1
    return result


def run(output, model_path=MODEL_PATH):
    embedding, ranker = load_model(model_path)
    known, unknown = sources()
    engine = Retriever(refs_for(known), embedding)
    rows = []
    for expected, condition, identifier, clip in examples(known, unknown):
        row = evaluate_clip(engine, ranker, clip)
        rows.append({"expected": expected, "condition": condition, "query_id": identifier, **row})
        if len(rows) % 100 == 0:
            print(f"Evaluated {len(rows)} clips", flush=True)
    policies = ("baseline", "one_window", "two_windows")
    report = {"model_sha256": sha256(model_path.read_bytes()).hexdigest(),
              "source_split": [SEED, KNOWN, UNKNOWN],
              "policy": {"window_score_floor": WINDOW_SCORE_FLOOR,
                         "window_margin_floor": WINDOW_MARGIN_FLOOR,
                         "minimum_frames": MIN_WINDOW_FRAMES},
              "summary": {name: counts(rows, name) for name in policies},
              "conditions": {condition: {name: counts([r for r in rows if r["condition"] == condition], name)
                                         for name in policies}
                             for condition in sorted({r["condition"] for r in rows})},
              "median_ms": {key: float(np.median([r[key] for r in rows]))
                            for key in ("baseline_ms", "total_ms")},
              "rows": rows}
    output.mkdir(parents=True, exist_ok=True)
    (output/"consensus.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("rows", "conditions")}, indent=2), flush=True)
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    run(args.output, args.model)
