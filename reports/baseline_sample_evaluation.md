# CR8 DIG — Transformed sample baseline

Reproducible synthetic benchmark of the original acoustic matcher, **not a trained ML model**.
Source recordings are separated into development and evaluation sets; each split has its own
reference index. All transformed clips are queries only. No commercial recordings are included.

Manifest SHA-256: `a5943c4a73cfb8443d0bd387ca2f4d6492f65382972451b3820faf66bee89db5`

Python 3.12.16; numpy 2.3.5, scipy 1.17.0, librosa 1.0.1.

## Experiment configuration

Each reference contributes 2 nominal 6-second excerpts beginning at [3, 10] seconds.
Transformations are tested individually, rather than in combinations.

| Transformation | Parameters |
|---|---|
| clean | none |
| quiet | gain=0.25 |
| noise_20db | snr_db=20 |
| speed_up | rate=1.15 |
| slow_down | rate=0.85 |
| pitch_up | semitones=3 |
| pitch_down | semitones=-3 |
| stretch_fast | rate=1.15 |
| stretch_slow | rate=0.85 |
| chopped | parts=3, order=[2, 0, 1] |
| looped | segment_seconds=2, repetitions=3 |
| layered | signal_to_backing_db=0, backing=synthetic percussion |
| low_pass | cutoff_hz=1200, order=6 |

Unchanged matcher settings: sample_rate=22050, fft_size=2048, hop_length=512, min_votes=15, min_distinct_hashes=8, min_query_coverage=0.08, ambiguity_ratio=0.8.

## Overall results

| Split | References | Known clips | Correct top-1 | Wrong matches | Missed | Inconclusive (known) | Unknown clips | False accepts | Correct rejections | Inconclusive (unknown) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| development | 4 | 104 | 48 (46.2%) | 0 | 56 | 0 | 14 | 0 (0.0%) | 14 | 0 |
| evaluation | 4 | 104 | 48 (46.2%) | 0 | 56 | 0 | 14 | 0 (0.0%) | 14 | 0 |

## Development — known excerpts by transformation

| Transformation | Correct / total | Top-1 | Wrong | Missed | Inconclusive |
|---|---:|---:|---:|---:|---:|
| clean | 8 / 8 | 100.0% | 0 | 0 | 0 |
| quiet | 8 / 8 | 100.0% | 0 | 0 | 0 |
| noise_20db | 8 / 8 | 100.0% | 0 | 0 | 0 |
| speed_up | 0 / 8 | 0.0% | 0 | 8 | 0 |
| slow_down | 0 / 8 | 0.0% | 0 | 8 | 0 |
| pitch_up | 0 / 8 | 0.0% | 0 | 8 | 0 |
| pitch_down | 0 / 8 | 0.0% | 0 | 8 | 0 |
| stretch_fast | 0 / 8 | 0.0% | 0 | 8 | 0 |
| stretch_slow | 0 / 8 | 0.0% | 0 | 8 | 0 |
| chopped | 8 / 8 | 100.0% | 0 | 0 | 0 |
| looped | 8 / 8 | 100.0% | 0 | 0 | 0 |
| layered | 0 / 8 | 0.0% | 0 | 8 | 0 |
| low_pass | 8 / 8 | 100.0% | 0 | 0 | 0 |

## Evaluation — known excerpts by transformation

| Transformation | Correct / total | Top-1 | Wrong | Missed | Inconclusive |
|---|---:|---:|---:|---:|---:|
| clean | 8 / 8 | 100.0% | 0 | 0 | 0 |
| quiet | 8 / 8 | 100.0% | 0 | 0 | 0 |
| noise_20db | 8 / 8 | 100.0% | 0 | 0 | 0 |
| speed_up | 0 / 8 | 0.0% | 0 | 8 | 0 |
| slow_down | 0 / 8 | 0.0% | 0 | 8 | 0 |
| pitch_up | 0 / 8 | 0.0% | 0 | 8 | 0 |
| pitch_down | 0 / 8 | 0.0% | 0 | 8 | 0 |
| stretch_fast | 0 / 8 | 0.0% | 0 | 8 | 0 |
| stretch_slow | 0 / 8 | 0.0% | 0 | 8 | 0 |
| chopped | 8 / 8 | 100.0% | 0 | 0 | 0 |
| looped | 8 / 8 | 100.0% | 0 | 0 | 0 |
| layered | 0 / 8 | 0.0% | 0 | 8 | 0 |
| low_pass | 8 / 8 | 100.0% | 0 | 0 | 0 |

## Interpretation and limits

- Top-1 = confirmed correct recording IDs / known queries. Non-confirmed results are misses
  or inconclusive; a candidate in an ambiguous list is not counted as correct.
- False acceptance = confirmed recording matches / out-of-library queries. Unknown clips
  include unrelated transformed recordings, noise and silence.
- A zero false-accept count on this small set does not establish a universal false-positive rate.
- The independent pitch and time transformations use Librosa; playback-speed changes use
  resampling and therefore alter both pitch and tempo.
- Thresholds are unchanged from the prior recognition milestone. This report is a baseline,
  not an accuracy claim for commercial music, real production effects, or microphone acoustics.
- All references share a single procedural synthesis recipe, and only four references are
  indexed per split. The benchmark does not test different artists, genres or large-catalog scale.
- Use development recordings to choose/tune a future model. Do not tune to these evaluation
  results; reserve a fresh source-disjoint final test set before claiming model generalisation.
- A source recording is present in its own split's reference index at inference, but it is
  absent from the other split. This reflects a retrieval task rather than classification of
  unseen labels without a reference library.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m src.sample_dataset
.\.venv\Scripts\python.exe -m src.evaluate_samples
```

The generated `baseline/results.csv` includes the expected ID, confirmed prediction,
status, top candidates, fingerprint evidence and processing time for every query.
Exact results can vary with dependency versions; repeat comparisons with the same manifest.
