# CR8 DIG

For the crate diggers and music lovers.

CR8 DIG is an independent computer science portfolio project exploring music
discovery, acoustic analysis and how recordings and genres influence each other.

## Inspiration

Inspired by WhoSampled, Shazam and Cornell Lab of Ornithology's Merlin Bird ID.
The project's vinyl interface is original, and CR8 DIG is not affiliated with
or endorsed by these platforms.

## Current prototype

- Python digital signal processing: synthetic audio, FFT, dominant frequencies,
  spectrograms, spectral peaks, fingerprint creation and synthetic offset matching.
- MusicBrainz recording search and documented sampling relationships in both directions.
- Cover Art Archive artwork with a vinyl fallback if images are unavailable.
- Clickable sample results and Lineage: navigate source recordings and later uses.
- Roots: a small, sourced historical genre influence graph, including South African music.
- My crate: save and reopen relationship metadata in browser storage. No audio files
  are stored. A saved entry can be reopened once the app is loaded, even if the
  music service is unavailable; full offline startup is not implemented.
- Mobile-first turntable with playback-driven vinyl rotation and local audio
  upload/microphone recording. The player does not stream catalog songs.
- Experimental acoustic recognition using a persistent SQLite reference index:
  identify a 3–15 second excerpt of locally indexed audio, and optionally
  follow a linked MusicBrainz recording into documented sampling relationships.

## Recognition V2.1 research

CR8 DIG includes an independently opt-in Siamese patch embedding, robust chroma
and alignment reranker, plus an administrator-only authorized-reference import
workflow. See [the annotated V2 engineering guide](docs/RECOGNITION_V2.md) for
training, reproduction, safeguards, benchmark limitations and deployment gates.
The experiment uses original synthetic material, not a commercial catalogue.

## Run locally (Windows PowerShell)

From the project root, use the existing CR8 DIG virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Visit http://localhost:5173/. The frontend defaults to http://localhost:8000.
Set VITE_API_URL in frontend/.env.local if using a different backend.
For microphone capture on a phone, use HTTPS (localhost is an exception).
Set MUSICBRAINZ_CONTACT to a project contact URL or email if deploying.

Run tests and check the frontend build:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
cd frontend
npm run build
```

## Try acoustic recognition

From the project root, generate two original synthetic reference recordings and
a query clip. No commercial music is downloaded or included.

```powershell
.\.venv\Scripts\python.exe -m src.demo_index
```

Restart the Python API after changing branches, then open the frontend, choose
**Upload audio** and select `.cr8dig/demo/amber_clip.wav` (inside this project).
Choose **Identify clip**. The expected match is **Amber Sequence**, roughly
four seconds into the reference. The other indexed demo is Ruby Sequence.
You can also play `amber.wav` on a different device and use **Record 12s**,
followed by **Identify clip**. A physical microphone match is not guaranteed:
noise, compression and speaker/acoustic effects can reduce the evidence.

To add a reference recording that you own or are authorised to index, prepare a
16-bit PCM WAV (mono or stereo, 3–600 seconds):

```powershell
.\.venv\Scripts\python.exe -m src.index_audio "C:\path\to\your-audio.wav" --id "my-record-001" --title "My track" --artist "My artist"
```

Optionally add `--musicbrainz-id <recording-uuid>` with the correct MusicBrainz
recording UUID to enable the result's **Explore documented samples** button.
Reusing the same local ID replaces that recording's fingerprints atomically.
The database lives at `.cr8dig/fingerprints.sqlite3` (override with the
`CR8_DIG_INDEX` environment variable). The demo and database are ignored by Git.
To use an independent experiment index, set this environment variable in the
terminal before running the demo/indexing command and the backend.

### How recognition works

1. In the browser, decode the selected clip and convert the first 15 seconds
   to 16-bit mono PCM WAV. Recordings automatically stop after 12 seconds.
2. POST the bytes to the local API (`/recognition`) only when the user selects
   Identify clip. The API validates the format, 3–15 second duration and
   4 MB body limit. Query audio is processed in memory, not saved by the backend.
3. Resample reference and query to 22,050 Hz; use a 2,048-sample Hann window
   and 512-sample hop to compute a spectrogram.
4. Extract spectral peaks and reuse the earlier peak-pair hash algorithm.
5. Look up hashes in SQLite, vote for consistent reference offsets (within
   one frame of jitter), and require a minimum amount of distinct evidence.
   Near-tied candidates are reported as ambiguous. The displayed percentage is
   query fingerprint coverage, **not a calibrated confidence probability**.

`GET /recognition/library` reports the number of indexed reference recordings.
There is no public reference-upload endpoint; only the developer's CLI can add
references. The local API is not hardened for public internet deployment.

## Transformed-sample benchmark

We need to measure the existing recogniser before training a machine learning
model or tuning a more robust algorithm. Generate and evaluate the controlled,
source-disjoint dataset:

```powershell
.\.venv\Scripts\python.exe -m src.sample_dataset
.\.venv\Scripts\python.exe -m src.evaluate_samples
```

The experiment creates eight original synthetic reference recordings, 208
labelled known excerpts (13 variants, two excerpts per source) and 28 unknown
controls. Development and evaluation contain different source recordings;
each split has a separate temporary index. The benchmark does not modify your
app's reference database. Audio, the manifest, CSV and JSON results live inside
`.cr8dig/sample-eval/` (ignored by Git).

- `manifest.json`: source IDs, expected labels, split, transform settings,
  RNG seed, duration and audio checksums.
- `baseline/results.csv`: per-query predictions, errors and fingerprint evidence.
- `baseline/summary.json`: overall and per-transform metrics.
- `baseline/report.md`: readable evaluation.
- [Recorded baseline snapshot](reports/baseline_sample_evaluation.md):
  observed results from the reference experiment, with dependency versions.

Use only the development split for tuning:

```powershell
.\.venv\Scripts\python.exe -m src.evaluate_samples --split development
```

For production model validation, reserve another fresh, source-disjoint test
set before choosing a model. The recorded baseline uses synthetic audio only;
it does not establish recognition accuracy for actual sampled music.
Librosa provides the independent
[pitch-shift](https://librosa.org/doc/1.1.0/api/generated/librosa.effects.pitch_shift.html)
and [time-stretch](https://librosa.org/doc/1.1.0/api/generated/librosa.effects.time_stretch.html)
effects. The original acoustic matcher was unchanged by the benchmark.

## Data and limitations

Recording metadata and documented samples come from MusicBrainz; artwork comes
from the Cover Art Archive. Coverage is incomplete and a missing relationship
does not prove a song has no samples. The Roots graph is an editorial starter
set, with links to historical sources, not a comprehensive taxonomy or a
prediction about a particular recording.

Acoustic matching currently recognises unchanged or slightly perturbed
excerpts against a small reference library. The default exact matcher is not a
trained machine learning model, source separator or commercial-song catalogue.
An opt-in experimental ranker now suggests possible altered sources from a
small separately curated catalogue, without a real-song accuracy claim. A successful recording match
can lead to documented sample relationships only when a correct MusicBrainz
recording ID was provided for that reference. Streaming-link processing,
scaled audio indexing, calibrated confidence and real-world performance validation
remain future milestones.

## Technologies

Python, NumPy, SciPy, Librosa, Matplotlib, SQLite, FastAPI, Pytest, React,
TypeScript, Vite, MusicBrainz and the Cover Art Archive.

## Cloud deployment

See [Deployment guide](docs/CLOUD_DEPLOYMENT.md) for Vercel + Render + Supabase, optional PostgreSQL storage, private seeding and validation. Local SQLite remains the default.

## Engineering review and offline machine learning

- [Engineering review, threat model and annotated code map](docs/ENGINEERING_REVIEW.md).
- [Offline supervised ranker study](reports/ml_ranker_v1.md): controlled, source-disjoint
  synthetic holdout experiment; the default API still uses the exact matcher.
- [Experimental model integration and local demo](docs/ML_RUNTIME.md): optional
  live inference, explicit candidate search, bounded private catalogue builder.
- [Deployment guide](docs/CLOUD_DEPLOYMENT.md): restricted PostgreSQL runtime role,
  separate admin credential, verified TLS and release checks.
- `scripts/bootstrap.ps1` verifies a fresh Windows clone without changing Git
  branches. Python 3.12 uses `requirements-dev.txt`; the existing local Python
  3.15 setup remains supported through `requirements.txt`.
