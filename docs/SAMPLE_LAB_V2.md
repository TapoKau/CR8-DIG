# Original-signal lab: expanded catalogue and research gate

## What changed and why

- **Eight fixed references**: the existing Amber and Ruby sequences, plus six new procedural pluck, chord and bass/percussion signals. None is a recreation of a real recording. The existing two identifiers, waveforms and exact hash format stay unchanged.
- A new offline benchmark compares exact offset voting and the **unchanged** frozen logistic ranker on identical PCM clips. Six fresh positive-source seeds and four out-of-library source seeds are fixed in code. Two historical demo recordings remain in the test catalogue, so this is not a wholly unseen-source holdout. Source recipes remain synthetic.
- The graph now includes source-linked genre influences and shortest directed paths using breadth-first search. This represents editorial research, not a claim that one genre exclusively created another or that particular recordings contain samples.
- Phone capture provides actionable permission errors, stops stale capture requests and sends bounded mono PCM at 22,050 Hz (maximum 661,544 bytes including header). Audio decoding and resampling take place in the browser; the API still enforces duration, body, concurrency and request budget.

## Quick results (local, 28 December 2026)

Eight references, seven transformation/channel conditions, two excerpts per reference. The 26 negative controls comprise four unseen source seeds with three variants and two excerpts plus silence and noise. Neither model was tuned against these results.

| Condition | Exact correct / 16 | Frozen ML correct / 16 |
|---|---:|---:|
| Clean | 14 | 12 |
| Speed-up (pitch and tempo together) | 0 | 12 |
| Slow-down (pitch and tempo together) | 0 | 12 |
| Chopped | 15 | 12 |
| Looped | 14 | 8 |
| Layered with percussion | 0 | 2 |
| Simulated room/microphone channel | 0 | 0 |
| **Total correct (112 known queries)** | **43** | **58** |
| Inconclusive known queries | 69 | 54 |
| Accepted wrong known queries | 0 | 0 |
| Unknown controls rejected (26) | 26 | 26 |

The room model adds three short reflections, a band-pass filter and 12 dB synthetic background noise. It is deliberately not a recording of a real phone. Bass/percussion and channel distortion are conspicuous weak points. **Do not label this real-song accuracy.** Small negative sample sizes also cannot prove a zero false-positive rate.

The full CI audit adds independent pitch-only and tempo-only transformations with librosa (four more conditions, 64 additional known queries). The quick local result does not include those conditions. See the workflow's `sample-lab-audit` JSON artifact for per-query outcomes and latency. A failing release gate or wrong accepted candidate requires review; never lower the frozen thresholds merely to improve this test.

## Reproduce on Windows

From the repository root and the existing Python environment:

```powershell
.\.venv\Scripts\python.exe -m src.sample_lab build
.\.venv\Scripts\python.exe -m src.sample_lab audit --full --output .cr8dig\sample-lab-audit
$env:CR8_DIG_INDEX = "$PWD\.cr8dig\sample-lab\fingerprints.sqlite3"
$env:CR8_DIG_ML_DEMO = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --no-access-log
```

Use a dedicated empty output directory; the generated lab is not your normal reference library. The build places original WAVs and a checked feature catalogue under the git-ignored `.cr8dig/sample-lab/` directory. In another terminal run the existing Vite frontend.

| Upload under `.cr8dig/sample-lab/clips/` | Expected local regression |
|---|---|
| `jade_clean.wav` | Exact match: Jade Resonance |
| `jade_speed_up.wav` | Exact inconclusive; experimental possible Jade Resonance |
| `jade_slow_down.wav` | Exact inconclusive; experimental possible Jade Resonance |
| `unknown.wav` | Neither matcher accepts a reference |
| `jade_room.wav` | Known challenging case; honest inconclusive result |

## Database and deployment

`python -m src.sample_lab seed-sql` **only writes a local SQL file**. It does not connect to a server. The file inserts six fixed synthetic metadata rows plus their exact fingerprints. It is a single PostgreSQL data-modifying CTE, not DDL. A duplicate ID fails atomically; the statement cannot update or delete existing recordings. The CI test runs it on disposable PostgreSQL and rolls back. Existing RLS, grants, schema version and metadata cache stay unchanged.

Before a hosted rollout, verify the current count, the six IDs do not exist, check the approved destination and apply the generated DML as administrator. Then verify IDs and fingerprint counts. Do not paste or export admin database credentials. The generated SQL and audio stay out of Git; the deterministic generator and test describe the full seed reproducibly.

For the Render preview, set **only** the non-secret service variable `CR8_DIG_ML_DEMO=1`. This mutually excludes `CR8_DIG_ML_CATALOG`. It builds a tiny trusted synthetic fixture once at process startup (locally observed under one second); temporary WAVs and JSON are removed after catalogue validation. No inference request can trigger fixture creation, training, database writes or catalogue expansion. The existing exact fingerprint path, quota and concurrency checks remain unchanged. Remove the opt-in or set it to 0 and redeploy to disable experimental mode; no DB deletion required. The production index count and experimental catalogue count are exposed independently in `/ready` when opted in.

## Physical-device acceptance (manual, not simulated)

1. Open https://cr8-dig.vercel.app on the actual phone over HTTPS. Try Safari on iOS and Chrome on Android when available.
2. Upload the original generated clean WAV from a trusted device. Identify clip and note the result. Try the speed-changed clip and use the separately labelled experimental search.
3. Play an original lab fixture from a *second device*, approximately 0.5 m away at a comfortable level, and tap Record 12s. Grant microphone permission. Confirm that the recording indicator disappears and playback can start.
4. Identify the recorded clip; inconclusive is a valid result. Record device/OS/browser, environment and outcome, not raw private audio. Repeat in a quieter room and at a different ordinary speaker distance. Stop if uncomfortable.
5. Deny microphone permissions once; verify helpful feedback and that upload remains available. Try an out-of-library control; do not treat a possible source as proof.
6. Record actual device results before calling acoustic microphone support complete.

## Study guide

- `src/sample_lab.py`: deterministic synthesis, matched-pair experiment, SQL generation and negative controls.
- `src/ml_runtime.py`: opt-in startup, immutable features and rejection rather than probability claims.
- `frontend/src/services/pcm.ts` and `recognitionApi.ts`: RIFF headers, downmix, resampling and explicit wire-size limits.
- `frontend/src/hooks/useMicrophone.ts`: browser permissions and recorder lifecycle.
- `frontend/src/data/roots.ts`: typed graph edges with sources and BFS traversal.
- `tests/test_sample_lab.py`: regression, startup option validation and transactional PostgreSQL seed test.
- `frontend/tests/`: Node's built-in tests for bounded PCM, graph invariants, path direction and cycles.

The next research task is new authorized real excerpts and real acoustic recordings, a source-disjoint validation and independent final test, and a scalable retrieval strategy. This release remains an experimental educational demonstration, not an attempt to recognize every recording or an alternative music streaming service.
