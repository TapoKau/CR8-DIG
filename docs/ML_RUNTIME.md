# Experimental altered-sample detection: engineering handover

## Decision

The original exact-fingerprint API remains the default. We added an **explicit
second search**, not a replacement or a silent confidence-based fallback.
After the normal Identify clip request, Find altered sample appears if an
administrator configured an experimental catalogue. Its response is intentionally
a different type: a possible source or an inconclusive result, no exact
timestamp, aligned fingerprint count, or confidence percentage.

The model is the frozen logistic regression from
[the offline experiment](../reports/ml_ranker_v1.md). Its coefficients,
standardization parameters, feature version and calibration thresholds are
stored in [models/chroma_logistic_v1.json](../models/chroma_logistic_v1.json).
The model was not tuned or trained again to make the demo work.

## From audio to decision

1. Browser converts a 3–15 second audio clip to PCM WAV; API limits body size
   to 4 MB and upload time to 15 seconds.
2. API validates the WAV before any expensive processing. The existing
   recognition slot and cloud request budget are shared by both search modes.
3. Extract chroma: energy distribution across the 12 pitch classes, independent
   of octave. Resample to 22,050 Hz, calculate a short-time Fourier transform
   (4096 samples, hop 1024), then pool adjacent frames and normalize.
4. Compare the query against each administrator-precomputed reference, checking
   12 pitch rotations and three tempo hypotheses. Derive seven numeric features.
5. Standardize each feature using the training means and scales, then compute
   the learned linear decision function:

   ```text
   z[j] = (feature[j] - mean[j]) / scale[j]
   score = intercept + sum(weights[j] * z[j])
   ```

6. Compare the best score with the runner-up. A candidate is returned only if
   the score is at least 1.1366505253314632 AND the lead is at least
   4.912858099257729. Both thresholds come from the previous calibration split,
   not the final holdout. These weighted-model logits are not probabilities.
   A tie or inadequate evidence yields an inconclusive result.

## Why separate libraries?

The exact index is SQLite or PostgreSQL; the experimental catalogue is a
small, immutable-in-memory JSON snapshot. The latter can be independently
curated (2–8 excerpts, up to 30 seconds each) and is clearly named in the
response. This avoids expensive online training, scanning a large audio
database, changing production DB privileges, or reading audio files at user
request. It is **not yet a scalable sample-search system**.

A future design should use licensed audio, segment long recordings, retrieve
a shortlist with an approximate-nearest-neighbor index and rerank with
alignment. It must be evaluated again when catalogue size, audio style,
features or training changes. Do not extrapolate the synthetic thresholds
to a large commercial library.

## Files to study

| File | Responsibility |
|---|---|
| `src/ml_features.py` | Signal processing, chroma and pair feature extraction |
| `src/ml_experiment.py` | Source-disjoint training, calibration, evaluation and numeric export |
| `models/chroma_logistic_v1.json` | Frozen coefficients, provenance, transform contract |
| `src/ml_runtime.py` | Strict artifact loading, read-only arrays, standardized scoring, abstention |
| `src/ml_catalog.py` | Private reference preparation and atomic JSON publishing |
| `src/api/app.py` | HTTP validation, quota, concurrency, routing |
| `frontend/src/types/recognition.ts` | Separate exact and experimental response contracts |
| `frontend/src/components/RecognitionPanel.tsx` | Explicit alternate search; no fabricated offset or confidence |
| `tests/test_ml_runtime.py` | Model parity, malformed inputs, ambiguity, unknown controls and real HTTP tests |

## Run a local demo (Windows PowerShell)

From the project root after installing the existing Python requirements:

```powershell
.\.venv\Scripts\python.exe -m src.ml_catalog demo
$env:CR8_DIG_INDEX = "$PWD\.cr8dig\ml-demo\fingerprints.sqlite3"
$env:CR8_DIG_ML_CATALOG = "$PWD\.cr8dig\ml-demo\catalogue.json"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --no-access-log
```

In another terminal run `cd frontend; npm run dev`. Upload
`.cr8dig/ml-demo/copper_sped_up.wav`, choose Identify clip and then
Find altered sample. This original generated clip is a sped-up version of
Copper Groove. The demo's exact database and ML catalogue contain the
same four references, separately from the normal index. Expected regression
examples:

| Clip | Exact search | Experimental search |
|---|---|---|
| copper_clean.wav | Copper Groove | Possible Copper Groove |
| copper_sped_up.wav | No match | Possible Copper Groove |
| outside_catalogue.wav | No match | Inconclusive |

The demo uses previously inspected holdout sources. It is an integration
regression, **not a fresh accuracy experiment or proof about real music**.
The numeric runtime was also replayed on the existing 118 held-out clips:
103/104 known candidates correct, one inconclusive, 14/14 unknown rejected;
no accepted wrong candidate. This reproduces the earlier result with the
frozen model, not independent validation.

To switch back, stop the API and remove the two optional environment variables
in that PowerShell session: `Remove-Item Env:CR8_DIG_ML_CATALOG, Env:CR8_DIG_INDEX`.
Restart the API normally. No original index or audio is deleted.

## Add your own authorized references

Put 2–8 authorized, mono/stereo PCM WAV excerpts (3–30 seconds, maximum
12 MB each) beside a local JSON manifest. Give each a unique, stable recording
ID and optional MusicBrainz recording UUID. Each file path must stay inside
the manifest directory; the CLI does not download or scrape music.

Example manifest (replace filenames and metadata):

```json
{
  "label": "My authorized originals",
  "references": [
    {"id": "source-01", "title": "Original One", "artist": "Artist", "file": "one.wav"},
    {"id": "source-02", "title": "Original Two", "artist": "Artist", "file": "two.wav"}
  ]
}
```

```powershell
.\.venv\Scripts\python.exe -m src.ml_catalog build .cr8dig\my\manifest.json .cr8dig\my\catalogue.json
```

Point `CR8_DIG_ML_CATALOG` at the new catalogue and restart. The JSON holds
derived chroma features and metadata, not playable song audio; treat it as
private catalogue data, not a permission-free substitute for audio. The
normal exact index remains independent. The optional MBID enables manual
exploration of documented relationships, not automatic proof of a sample.

## API example

`POST /recognition?mode=experimental` with `Content-Type: audio/wav` uses
the same raw WAV body as the original endpoint. Key result fields are
`method: experimental_ml`, `model_id`, `catalogue`, `indexed_recordings`,
`status: candidate | inconclusive` and `candidate` (or null).
The candidate includes the recording identity and decision score/margin;
these scores are for engineering diagnostics, not percentages.
An unconfigured experimental mode returns HTTP 503. Invalid mode values
return HTTP 422. The default endpoint retains the old exact response, adding
`experimental_available: true` only when a catalogue is configured.

## Security and operational release gate

- No endpoint accepts model paths, model artifacts, catalogue writes or
  arbitrary inference parameters. Only the server admin can configure them.
- JSON is size-limited and shape-checked at startup. Invalid explicitly
  configured artifacts stop startup. No pickle/joblib deserialization.
- Limit the scan to eight small references; clip duration, content length,
  concurrency and cloud quotas are shared. Set BLAS/OMP threads to one for
  predictable CPU usage. This is a bounded prototype, not a hard wall-clock
  CPU time limit; a hostile client could still exhaust the shared quota.
- No raw query audio is saved. Existing request logs omit filenames,
  metadata queries and audio contents.
- No change to database roles, privileges or secrets. Cloud exact matching
  still uses the restricted TLS login. Experimental mode defaults off.
- Do not set the optional hosting variable until a trusted catalogue has
  been prepared and deployed by the administrator. CORS is not user
  authentication. Public deployment still requires provider validation,
  cost/quotas, monitoring, abuse controls and real-device testing.
- A larger independent dataset of authorized recordings, difficult unknowns,
  mixed/drum-heavy samples and actual microphone recordings is required
  before a production release.

To reproduce training and export, use the prior commands from
[the offline report](../reports/ml_ranker_v1.md). The experiment now also
writes `model.json` next to the report, using the same feature contract.
Compare artifacts and review validation before replacing the versioned
model; a different trained model should receive a new version.
