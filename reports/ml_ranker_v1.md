# CR8 DIG — Offline supervised ranker, experiment v1

**Research result, not a public recognition accuracy claim.** A logistic
regression candidate ranker combines chroma alignment scores, pitch-class
rotation, tempo hypotheses and local matching. The existing API continues
using exact fingerprints by default. The later [experimental runtime integration](../docs/ML_RUNTIME.md)
exports this same frozen model for a separate opt-in search. No commercial audio is included.

- Train: 4 original development references, 118 queries, 472 labelled candidate pairs.
- Calibration: the previous evaluation split, including 104 known and 14 unknown queries.
- New holdout: 4 previously unused procedural reference sources, 104 known
  clips and 14 unknown controls (4 additional reference seeds, 2 unknown seeds,
  independent noise seed, and deterministic silence).
- Training/calibration manifest SHA-256: `a5943c4a73cfb8443d0bd387ca2f4d6492f65382972451b3820faf66bee89db5`
- Holdout manifest SHA-256: `5dcbadecfdff52f83e8587cf398490861610e54192b5767c8c3447e5165681f1`
- scikit-learn 1.8.0, NumPy 2.3.5, FFT 4096, hop 1024,
  time pooling 2, tempo factors [0.85, 1.0, 1.15] and all 12 pitch-class shifts.
- Score cutoff 1.136651; winner/runner-up margin 4.912858.
  Selected from calibration scores only, requiring zero accepted wrong/unknown calibration results.

| Held-out result | Exact fingerprint baseline | Supervised ranker |
|---|---:|---:|
| Correct known top-1 | 48/104 (46.2%) | 103/104 (99.0%) |
| Missed known | 56 | 1 |
| Wrong confirmed known | 0 | 0 |
| False accept (unknown) | 0/14 | 0/14 |
| Correct rejection (unknown) | 14/14 | 14/14 |

Calibration: 104/104 correct known and 14/14 unknown rejected.

| Transformation | Supervised correct / 8 |
|---|---:|
| clean | 8/8 |
| quiet | 8/8 |
| noise_20db | 8/8 |
| speed_up | 8/8 |
| slow_down | 8/8 |
| pitch_up | 8/8 |
| pitch_down | 8/8 |
| stretch_fast | 8/8 |
| stretch_slow | 8/8 |
| chopped | 8/8 |
| looped | 7/8 |
| layered | 8/8 |
| low_pass | 8/8 |

Median offline feature time: 32.45 ms per query for only
four candidates on the test environment with one BLAS thread. Not an end-to-end
cloud latency estimate. The baseline and ranker were compared on the same holdout;
the one missed transformed clip was looped. No accepted wrong or unknown clips
on these 14 unknown controls does not establish a population false-positive rate.

**Limits**: synthetic procedural compositions share one synthesis recipe; pitch
shifts, time changes and added percussion are controlled single transformations.
No real commercial recordings, microphones, complex production or catalogue scale.
This small result is encouraging but cannot establish broad generalization. The
held-out source seeds are fixed and published for reproducibility; do not reuse
them to claim a final test after changing the model. Version 2 needs fresh
authorized source-disjoint audio and more hard negatives.

Reproduce locally: `python -m src.sample_dataset`, then
`python -m src.ml_experiment`.
The complete report and numeric learned parameters are generated into
`.cr8dig/ml-holdout-v1/ranker/report.json`; no executable model pickle.
