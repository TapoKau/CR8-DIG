"""Supplemental independent pitch/time audit with local FFmpeg Rubber Band.

Not a replacement for the full librosa CI audit. Unlike ordinary resampling,
pitch and tempo are varied independently. No input URL, downloaded audio,
runtime inference dependency, or change to the frozen V2.1 model is involved.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np

from src.acoustic_features import SAMPLE_RATE
from src.metric_consensus_study import (counts, evaluate_clip, SEED as CONSENSUS_SEED,
                                        KNOWN as CONSENSUS_KNOWN, UNKNOWN as CONSENSUS_UNKNOWN)
from src.metric_runtime import MODEL_PATH, Retriever, load_model
from src.metric_study import PARTITIONS, RECIPES, clean_audio, refs_for
from src.sample_lab import LabSource, quantized

SEED = 29000
KNOWN = 24
UNKNOWN = 24
# Fixed perturbations, not selected from outcomes. Three semitones changes
# pitch by 2^(3/12); the tempo hypotheses do not change nominal pitch.
VARIANTS = {"pitch_up": (2**(.25), 1.),
            "pitch_down": (2**(-.25), 1.),
            "tempo_fast": (1., 1.15),
            "tempo_slow": (1., .85),
            "combined": (2**(.25), 1.15)}
DEFAULT_OUTPUT = Path(".cr8dig/metric-pitch")


def rubberband(audio, variant, executable="ffmpeg"):
    """Pure local effect on four to six seconds of generated PCM input."""
    x = np.asarray(audio, dtype="<f4")
    if x.ndim != 1 or not 4*SAMPLE_RATE <= len(x) <= 6*SAMPLE_RATE or not np.isfinite(x).all():
        raise ValueError("Expected four to six seconds of finite mono audio.")
    pitch, tempo = VARIANTS[variant]
    command = [executable, "-hide_banner", "-loglevel", "error", "-nostdin",
               "-threads", "1", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1",
               "-i", "pipe:0", "-af", f"rubberband=pitch={pitch:.8f}:tempo={tempo:.8f}",
               "-t", "9", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1"]
    result = subprocess.run(command, input=x.tobytes(), capture_output=True,
                            check=True, timeout=15)
    y = np.frombuffer(result.stdout, dtype="<f4").copy()
    if not len(y) or len(y) > 9*SAMPLE_RATE or not np.isfinite(y).all():
        raise ValueError("Invalid transformed signal.")
    return quantized(y/max(1., np.max(np.abs(y))/.98))


def sources():
    all_ranges = [*PARTITIONS.values(), (CONSENSUS_SEED, CONSENSUS_KNOWN, CONSENSUS_UNKNOWN)]
    if any(set(range(SEED, SEED+KNOWN+UNKNOWN)).intersection(range(a, a+k+u))
           for a, k, u in all_ranges):
        raise ValueError("Pitch study overlaps an earlier source partition.")
    group = [LabSource(f"cr8-pitch-{i:03d}", f"Pitch {i+1:03d}", SEED+i,
                       RECIPES[i % len(RECIPES)]) for i in range(KNOWN+UNKNOWN)]
    return group[:KNOWN], group[KNOWN:]


def run(output, model_path=MODEL_PATH):
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise RuntimeError("A local FFmpeg build with the rubberband filter is required.")
    version = subprocess.run([executable, "-version"], text=True, capture_output=True,
                             check=True, timeout=10).stdout.splitlines()[0]
    embedding, ranker = load_model(model_path)
    known, unknown = sources()
    engine = Retriever(refs_for(known), embedding)
    rows = []
    for index, source in enumerate((*known, *unknown)):
        start = 2 if index % 2 == 0 else 7
        clip = clean_audio(source)[start*SAMPLE_RATE:(start+6)*SAMPLE_RATE]
        expected = source.id if index < len(known) else None
        for condition in VARIANTS:
            audio = rubberband(clip, condition, executable)
            evidence = evaluate_clip(engine, ranker, audio)
            rows.append({"expected": expected, "condition": condition,
                         "query_id": f"{source.id}-{condition}", **evidence})
        if len(rows) % 40 == 0:
            print(f"Evaluated {len(rows)} independent pitch/time clips", flush=True)
    policies = ("baseline", "one_window", "two_windows")
    report = {"method": "local FFmpeg rubberband", "ffmpeg_version": version,
              "model_sha256": sha256(model_path.read_bytes()).hexdigest(),
              "source_split": [SEED, KNOWN, UNKNOWN], "variants": VARIANTS,
              "summary": {p: counts(rows, p) for p in policies},
              "conditions": {c: {p: counts([r for r in rows if r["condition"] == c], p)
                                 for p in policies} for c in VARIANTS},
              "rows": rows}
    output.mkdir(parents=True, exist_ok=True)
    (output/"pitch.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}, indent=2), flush=True)
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    run(args.output, args.model)
