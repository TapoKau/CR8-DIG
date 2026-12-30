# CR8 DIG — temporal corroboration and pitch/time research

## Objective

The V2.1 recognizer uses a frozen learned embedding and calibrated alignment-based reranker. A nearest result is not proof of a sample relationship. The first fresh synthetic holdout rejected 324/325 unknown clips, leaving one false candidate. Rather than tuning thresholds on that holdout, this follow-up studies an additional, rejection-only temporal policy on new source seeds. **This is a research branch, not a deployed change.**

## Design and data split

- The two disjoint local audits use the exact frozen V2.1 model SHA-256
  `6d0752ec90ef32df34ace73f6d6a863a000f41c47e9feef7808e5d0b6c2bdebf`.
- Temporal study: source seeds 28000–28095, 32 indexed recordings and 64 never-indexed recordings. Each is evaluated under eight predetermined transformations, with 32 extra equal-RMS unknown/unknown mixtures and four silent/noise/percussion/tone controls. That yields 256 known and 548 unknown queries.
- Pitch/time study: independently reserved seeds 29000–29047, 24 indexed and 24 unindexed recordings. Five independent pitch/tempo settings are chosen before evaluation. 120 known and 120 unknown queries.
- All sources are original procedural recordings; no copyrighted music, streaming downloads, model service or real microphone recordings are involved. These studies cannot establish real-song performance.
- The baseline applies the original absolute score and runner-up margin. Only when it accepts, the proposed guard scores each nonoverlapping half of the already extracted chroma frames. Both windows must have at least 24 frames (roughly 2.2 s), and each supporting half must choose the same candidate, have a score of at least 0, and lead the runner-up by at least 1. The alternate one-window policy requires at least one supporting half; the strict two-window policy requires both. No guard may accept a baseline rejection or propose a different candidate. These are fixed prospective research gates, not calibrated probabilities or confirmed sample relationships.
- Similarity between repeated or looped halves does not create statistically independent evidence. Corroboration is a stronger signal, not proof.
- FFmpeg Rubber Band is used only as a local research tool to test independent time-stretch and pitch-shift, rather than resampling both together. It is not a runtime service dependency. A four-second 440 Hz diagnostic measured 523.2 Hz after a three-semitone pitch increase (4.000 s), 370.0 Hz after a three-semitone decrease (4.000 s), and approximately 441.9 Hz at 3.478 s / 441.4 Hz at 4.706 s after the tempo-only changes. The existing librosa-based full CI audit is a separate required check.

## Temporal results (fresh split)

| Policy | Correct known (256) | Wrong known | Missed known | Rejected unknown (548) | False accepts |
|---|---:|---:|---:|---:|---:|
| Frozen baseline | 251 | 0 | 5 | 547 | 1 |
| One supporting window | 249 | 0 | 7 | 547 | 1 |
| Both supporting windows | 213 | 0 | 43 | 548 | 0 |

The stricter policy removed the false candidate on this split but lowered known-source recall from 98.05% to 83.20%. Local median total research latency was 126.7 ms versus 111.6 ms for the baseline (across accepted and rejected queries; not hosted service latency). Zero observed false accepts is not a guarantee of zero future false accepts. The one-window variant did not address the false acceptance. Do not promote either variant to a confirmed-match claim or silently switch the live recognizer.

## Independent pitch and tempo results (fresh split)

Each of the five conditions has 24 known and 24 unknown queries.

| Condition | Baseline correct known | Strict two-window correct known |
|---|---:|---:|
| Pitch +3 semitones | 24/24 | 23/24 |
| Pitch -3 semitones | 24/24 | 23/24 |
| Tempo 1.15× | 24/24 | 24/24 |
| Tempo 0.85× | 24/24 | 23/24 |
| Pitch +3 semitones and tempo 1.15× | 24/24 | 22/24 |
| Total | 120/120 | 115/120 |

All three policies rejected 120/120 unknown controls and had zero wrong known acceptances. The one-window policy also obtained 120/120 known. This result is promising for modified synthetic samples, but uses only 24 indexed source recordings and artificial waveforms. The FFmpeg build used was 7.1.6. Do not treat clips from the same recording as independent real-world observations.

Across these two *separate* fresh studies, the baseline recovered 371/376 known clips and rejected 667/668 unknown clips; the strict policy recovered 328/376 and rejected 668/668. These pooled counts describe the specific experiment mixture, not a deployed accuracy estimate or a reason to select/tune a new policy against these same evaluation results.

## How to reproduce

From the repository root in PowerShell, after installing the project's requirements (the pitch audit additionally needs a local FFmpeg build with the `rubberband` filter):

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_metric_*_study.py" -v
.\.venv\Scripts\python.exe -m src.metric_consensus_study --output .cr8dig\metric-consensus
.\.venv\Scripts\python.exe -m src.metric_pitch_study --output .cr8dig\metric-pitch
```

Full per-query JSON is kept in the ignored local directory. Reports contain synthetic IDs and scores, not music recordings or secrets. Both commands are offline and neither imports/deploys a catalogue, accesses a network service, nor touches the production matcher. The bounded command uses a fixed input/output format, validated audio size, fixed effects, no shell invocation and a subprocess timeout.

## Release gate

The primary V2.1 pull request (#14) remains a draft while GitHub's tests and full independent librosa audit are queued. The local frontend production build, lint and five Node tests passed, as did nine locally run additional Python research unit tests. The new research is kept separately to avoid replacing the queued PR checks. Future work should assess a tiered result (inconclusive, possible candidate, temporally corroborated candidate) on a fresh and more representative licensed corpus before changing live UX. No deployment, catalogue write, configuration or role change is approved by this report.
