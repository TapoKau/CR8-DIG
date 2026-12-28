# CR8 DIG recognition V2.1 — engineering study and release gate

## Objective and scope

Build our own recording/sample retrieval engine, instead of sending recorded audio to a commercial recognition provider. MusicBrainz still provides metadata and documented relationships after a recording is identified. It is not the acoustic recognition engine. CR8 DIG does not download, stream or reconstruct existing protected music. All research audio in this revision is original procedural material; authorized WAVs can be supplied privately by artists/operators later.

### Architecture

```text
Phone microphone / uploaded clip
         |
         v  bounded in-browser mono 22,050 Hz PCM
FastAPI /recognition (same 4 MB, 15-second, quota and concurrency guards)
         |                         |
         | exact                   | explicit metric mode
         v                         v
PostgreSQL offset votes       robust chroma (soft noise-floor subtraction)
         |                         |
         |                         v
         |                   overlapping ~3s pitch-relative patches
         |                         |
         |                         v
         |                   shared 83 -> 64 -> 24 Siamese encoder
         |                         |
         |                         v  cosine similarity shortlist (at most 16)
         |                   time/pitch-aware alignment + learned reranker
         |                         |
         v                         v
Confirmed reference match    Possible source OR inconclusive
         |                         |
         +-----------+-------------+
                     v
      MusicBrainz relationship lookup (only with linked recording MBID)
```

Exact fingerprinting is unchanged. The existing V1 experimental model remains separately supported. V2 is opt-in with its own model ID and feature contract; the frontend only exposes the V2 search when the backend advertises it. V2 does not return an exact timestamp, a certainty percentage, or assert that a recording contains an actual sample. An inconclusive result is valid.

## What to study, in order

1. **DSP** — `src/metric_features.py`: convert to a standard sampling rate; STFT (FFT size 4096, inherited hop 1024); estimate a per-frequency noise floor from the 30th percentile; subtract softly; select tonal peaks. Pool two frames into a normalized 12-class chroma. The formula favors narrowband tonal energy rather than letting broadband noise dominate. This is not full source separation. Relative pitch interval and pitch-class Fourier magnitudes are invariant to integer circular chroma rotations.
2. **Metric learning** — `src/metric_network.py`: both inputs use the same two affine layers and tanh nonlinearity. The 83-element time-ordered patch descriptor becomes a 24-dimensional unit vector. For positive pairs the loss is squared Euclidean distance; for negatives it is squared hinge distance from the fixed contrastive margin (1.15). Backpropagation differentiates normalization and tanh, and Adam updates the shared weights. Negative pairs include different recordings with the same instrument family. Feature standardization, weights and optimization state are fitted on training sources only. This is handwritten NumPy neural-network training, rather than PyTorch: it is small enough to inspect and requires no new production dependency or GPU.
3. **Retrieval** — `src/metric_runtime.py`: calculate cosine similarities across all precomputed vectors with a matrix multiply, group overlapping reference patches by recording, and keep at most 16 references. Then rerank with robust chroma alignment over 12 rotations and three tempo hypotheses and the two learned embedding evidence features. The rerank model is logistic regression, not the embedding network; the two stages have different responsibilities. An accepted candidate requires both positive absolute model evidence and a calibrated lead over the runner-up. A large lead between two low-quality candidates is insufficient.
4. **ML engineering** — `src/metric_study.py`: disjoint source seeds for fitting, calibration, final holdout, scale audit and the live demo. The final holdout does not train the network or choose thresholds. The frozen model is a numeric JSON file; no pickle or remote model download. The feature version, thresholds, source partitions and training counts are stored in the artifact. Re-running optimization with different library versions can produce small numeric differences; compare the report rather than assuming bitwise equality.
5. **Backend and data security** — `src/reference_import.py`: an administrator prepares local recordings only after attesting indexing permission, labels a bounded excerpt, hashes the exact WAV bytes, checks paths/size/identity and writes a reviewed batch. Import uses a single transaction and INSERT only; duplicate IDs roll back the batch. Existing read-only runtime role, RLS, verified TLS and atomic quota remain unchanged. The API cannot create reference recordings, access the administrator credential or accept a training/upload-to-catalogue request.
6. **Frontend** — `frontend/src/components/RecognitionPanel.tsx`: the existing turntable stays unchanged; the V2 mode appears only when configured; quiet or possibly clipped recordings get actionable feedback. Those quality hints use amplitude, not an unreliable claim to measure ambient SNR. No audio is sent to another recognition company.

## Evaluation protocol and first failure

The first V2 prototype used training seed range 21000, calibration range 22000 and holdout range 23000. That revision recovered 376/384 known synthetic queries (V1: 169/384) and rejected 123/123 holdout unknowns, but accepted one wrong looped candidate whose true source was missing from the shortlist. A separate older synthetic unknown demo also produced a candidate. **We rejected that revision for public release.** Its model SHA-256 was `005efa1b52d841a68d3d374d754df7e4f3c6e7b308f97c2b5883f0734cc72f52`.

V2.1 increased the bounded shortlist from 12 to 16 and required positive absolute classifier evidence with predeclared safety slack. Calibration now uses fresh 26000-range sources and includes chopped/looped unknowns, quiet/tonal and non-musical controls. The 23000-range study is a development diagnostic, **not** our new evaluation. The final reserved test uses independent 27000-range seeds (32 indexed source recordings, 20 out-of-library sources plus five controls). The training split remains 21000-range (16 known, eight unknown), the independently reserved scalability range is 24000, and the 25000-range demo fixtures are not training or holdout sources. Previously deployed eight lab recordings are kept for regression only.

Calibration recovered 384/384 known synthetic queries, with 389/389 unknowns rejected, using 960 contrastive pairs and 6,224 supervised ranker pairs. Those are calibration results, **not test accuracy**. Inspect the final JSON from the `metric-research` CI job (`metric-v21-holdout` artifact). The full run includes independent pitch and tempo modifications as well as noise, chopping, loops and layered percussion. The V1 comparator scans the same larger catalogue offline (its public runtime was capped at eight). No real-song or physical-phone accuracy is implied by either run.

### Acceptance before enabling V2

- Verify the final frozen-model report, correct and wrong accepted candidate counts, unknown rejections by condition, and shortlist recall; don't tune to this held-out split.
- A wrong or unknown accepted candidate blocks a **confirmed-match** claim. For any experimental public opt-in, review failures and residual false-candidate risk with the owner first. Do not silently promote scores to confirmed relationships. No hosted data or settings are changed by CI.
- Python, disposable PostgreSQL, HTTP bounds, model validation, frontend build and lint all pass before merge. Verify hosted `/ready` and actual upload after deployment.
- Physical phone microphone success is a distinct acceptance item. Record only device/browser/outcome, not private surrounding audio.

## Reproduce (Windows PowerShell)

Use Python 3.12 for CI parity. In the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
# Training defaults to a private output, not the deployed weights.
.\.venv\Scripts\python.exe -m src.metric_study train --output .cr8dig\my-study
.\.venv\Scripts\python.exe -m src.metric_study holdout --full --output .cr8dig\my-study --model .cr8dig\my-study\model.json
.\.venv\Scripts\python.exe -m src.metric_study scale --output .cr8dig\my-scale
# Local V2 demo: startup uses only the fixed original lab catalogue.
$env:CR8_DIG_METRIC_DEMO = "1"
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --no-access-log
```

The normal exact library is separately configured. To prepare the 16 original V2 demo references and review their exact fingerprints (no remote connection):

```powershell
.\.venv\Scripts\python.exe -m src.metric_study demo-seed-sql --output .cr8dig\metric-seed
```

This writes a private batch and `append.sql`. An administrator separately approves the target, verifies that the 16 new IDs do not already exist and runs the single append statement. The script itself doesn't connect to Supabase. No database schema or privileges are changed. The exact index remains the SQL table used by the existing matcher. The V2 startup builds the 24-reference synthetic catalogue from immutable original-signal recipes. Disable by unsetting `CR8_DIG_METRIC_DEMO` and restarting; no data deletion is needed. `CR8_DIG_METRIC_CATALOG` is a mutually exclusive trusted catalogue artifact path.

## Import your own authorized music references

Audio files must already be in your possession, in 16-bit PCM WAV, 3–600 seconds, under 64 MB. The rights note is only an operator attestation, not a license check. Don't use streaming-service downloads or music you lack permission to index. Files and metadata in a private manifest remain inside `.cr8dig/`, which Git ignores. A recording can have an optional MusicBrainz recording MBID (UUID); only that ID connects the acoustic result to verified documented relationships. The exact index uses the entire permitted WAV, while V2 v2.1 uses one at-most-30-second excerpt selected with `metric_start_seconds` (default 0). Full-source long-track segmentation requires a later version.

Example manifest (`.cr8dig/authorized/manifest.json`, replace placeholders with your own recording details and permission):

```json
{
  "label": "Authorized sources",
  "references": [
    {
      "id": "artist-original-001",
      "title": "My original recording",
      "artist": "Participating artist",
      "file": "artist-original-001.wav",
      "metric_start_seconds": 0,
      "rights": {
        "basis": "permission",
        "indexing_authorized": true,
        "evidence": "Private permission reference recorded by the administrator"
      }
    }
  ]
}
```

Prepare up to 32 records per batch, inspect the private batch summary and rights, then copy the printed batch SHA-256 into the command. The private `batch.json` contains permission notes and fingerprints; never publish it. `metric_catalogue.json` excludes rights notes and raw audio. The fingerprint append is atomic but doesn't pretend to establish that rights are genuine.

```powershell
.\.venv\Scripts\python.exe -m src.reference_import prepare .cr8dig\authorized\manifest.json .cr8dig\prepared-01
# Review digest/IDs first; use an isolated local index.
.\.venv\Scripts\python.exe -m src.reference_import append-local .cr8dig\prepared-01\batch.json --index .cr8dig\authorized.sqlite3 --reviewed-sha256 REVIEWED_SHA256 --confirm-append
# Combine two or more authorized references (maximum 128) into a new V2 catalogue.
.\.venv\Scripts\python.exe -m src.reference_import merge-metric .cr8dig\approved-metric.json .cr8dig\prepared-01\metric_catalogue.json .cr8dig\prepared-02\metric_catalogue.json --label "Approved catalogue"
```

For a **separately approved** cloud import, use `append-cloud` with the reviewed SHA and confirmation flag from a private administrator shell whose `CR8_DIG_ADMIN_DATABASE_URL` uses verified TLS. Never store the administrator DSN in Render, Vercel or source files. A catalogue with at least two authorized excerpts can be loaded by setting `CR8_DIG_METRIC_CATALOG` locally (unset `CR8_DIG_METRIC_DEMO` first). Separate administrator approval is required for hosting a licensed vector catalogue, not merely consenting to private playback.

## Scale and next design decision

The current implementation caps V2 at 128 references and up to 30 seconds apiece. The expensive rerank has at most 16 inputs, regardless of catalogue count. This is bounded in-memory vectorized exact cosine search, not a claim of million-recording throughput. `scale` exercises 8, 32, 64 and 128 synthetic references and records candidate count, memory and latency for a fixed query. A future larger catalogue should store versioned, per-recording segment vectors with a pgvector cosine index inside a private PostgreSQL schema and use read-only runtime permissions. We deliberately avoid an unneeded hosted extension/migration until load testing demonstrates the need; the current hosted exact fingerprint index already uses PostgreSQL. Recalibrate against catalogue size, real permitted recordings, varied devices and difficult unknown negatives before extending coverage.
