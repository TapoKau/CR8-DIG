# CR8 DIG — private authorized recording evaluation

## What this milestone does

The engine has promising controlled synthetic results. The next question is
whether it works on actual recorded audio, including a phone microphone, mixed
instruments, and excerpts used in a different track. This offline evaluator
reuses the exact fingerprint engine and frozen V2.1 model. It does not train,
download music, call a commercial recognition provider, or change a cloud
database. The experiment is deliberately not the live recognition endpoint.

**No real-recording result is claimed until authorized audio is supplied and
actually evaluated.** The unit/integration tests use original procedural audio
only. A user-supplied permission declaration is not a legal verification of rights.

## Prepare a small, honest first dataset

1. Start with 3–5 recordings you created or received permission to use for
   private evaluation and indexing. Obtain permission before expanding public
   indexing. Keep the files local and outside the repository's tracked files.
2. Reserve at least one separate recording as a negative control: do not
   include it in the indexed references. More independent unknown sources are
   better than repeatedly slicing one unknown song.
3. Each known query is a 3–15-second excerpt, separately captured microphone
   recording, or authorized derivative with a known source. Use distinct test
   files rather than sending the complete original file back as its own test.
4. Use honest conditions: an excerpt cut directly from the original is a
   controlled clean query, not a real-world sample discovery. If you have
   permission to evaluate a track containing a sample from one of the indexed
   recordings, label its known source(s). Test multiple source recordings in
   the same clip as their own condition. Use private aliases for all IDs.
5. Record source offsets if known. The exact fingerprint engine indexes the
   full permitted WAV, while V2.1 indexes one at-most-30-second excerpt.
   Report a known sample outside that excerpt separately; don't misinterpret
   a coverage limitation as a test of a fully indexed catalogue.

Both reference and query files must be supported mono/stereo 16-bit PCM WAVs,
with 8–96 kHz sample rate. References are 3–600 seconds, up to 64 MB; queries
are 3–15 seconds and up to 4 MB. If you already have a recording in another
format and permission to use it, convert it locally without overwriting the
original. Example for a user-provided file using installed FFmpeg:

```powershell
ffmpeg -n -i ".cr8dig\authorized\my-recording.mp3" -ac 1 -ar 22050 -c:a pcm_s16le ".cr8dig\authorized\my-recording.wav"
```

For a controlled clean test, extract six seconds starting two seconds into a
permitted reference; this is not a substitute for a separately captured phone
or real sampled-track query:

```powershell
ffmpeg -n -ss 2 -i ".cr8dig\authorized\my-recording.wav" -t 6 -ac 1 -ar 22050 -c:a pcm_s16le ".cr8dig\authorized\query-clean.wav"
```

## Manifest (private)

Save as `.cr8dig/authorized/manifest.json`. Do not copy permission documents,
contract text, secrets, or real names into the repository or evaluation report.
The private note can be a short reference to permission held separately.
Replace the sample IDs and filenames with your actual authorized material.

```json
{
  "schema_version": 1,
  "dataset_kind": "authorized_recordings",
  "label": "Private first recording study",
  "references": [
    {
      "id": "ref-001",
      "title": "Recording A",
      "artist": "Private alias A",
      "file": "reference-a.wav",
      "metric_start_seconds": 0,
      "rights": {
        "basis": "original",
        "indexing_authorized": true,
        "evidence": "Original recording held privately by the operator"
      }
    },
    {
      "id": "ref-002",
      "title": "Recording B",
      "artist": "Private alias B",
      "file": "reference-b.wav",
      "metric_start_seconds": 0,
      "rights": {
        "basis": "permission",
        "indexing_authorized": true,
        "evidence": "Artist permission recorded privately"
      }
    }
  ],
  "queries": [
    {
      "id": "query-001",
      "origin_group": "source-a",
      "condition": "clean",
      "file": "query-a.wav",
      "expected_reference_ids": ["ref-001"],
      "source_windows_seconds": {"ref-001": [2, 8]},
      "rights": {
        "basis": "original",
        "evaluation_authorized": true,
        "evidence": "Controlled excerpt of authorized reference A"
      }
    },
    {
      "id": "query-002",
      "origin_group": "source-unindexed",
      "condition": "unrelated",
      "file": "query-unknown.wav",
      "expected_reference_ids": [],
      "rights": {
        "basis": "permission",
        "evaluation_authorized": true,
        "evidence": "Separate permitted unindexed recording"
      }
    }
  ]
}
```

Use the same `origin_group` for clips that originate from the same source set.
The expected list is empty for an out-of-library negative; a query with known
multiple sources has two or more IDs (at most five). Label it `multi_source`
or `layered`. Other valid conditions include `microphone`, `pitch`, `tempo`,
`chopped`, `looped`, `silence`, and `other`. Source windows describe seconds
in the reference recording, **not** playback seconds in the transformed query.
Omit the optional window when the exact source location is unknown.

The declared dataset kind can be `authorized_recordings`, `synthetic_fixture`,
or `mixed`. This describes the operator-supplied files, not an automatic
determination of whether something is genuine commercial music.

## Run the private evaluation

In the project root using the existing virtual environment:

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_authorized_eval.py" -v
.\.venv\Scripts\python.exe -m src.authorized_eval .cr8dig\authorized\manifest.json --output .cr8dig\authorized\report-01.json
```

The experiment prepares and verifies an authorized reference batch in an
isolated temporary directory, builds an isolated SQLite index and frozen V2
catalogue, evaluates each query without exposing its expected label to either
engine, and removes its temporary index/catalogue when complete. The only
persistent output is a private JSON report (new filename required). It contains
pseudonymous IDs, expected/predicted IDs, statuses, condition, timing, source
scope, and aggregate metrics; not raw audio, fingerprints, titles, file paths,
credentials, or permission notes. The SHA-256 values identify the manifest
and model for reproducibility. The manifest and raw files remain local. On
Windows, keep the directory under your own account's protected storage; file
mode bits are not a replacement for Windows access controls.

The command accepts no network URLs, authorizes no remote write, and does not
use the configured default index. File containment, explicit permissions,
unique IDs, duplicate byte hashes, finite/bounded query durations and report
non-overwrite are checked. Exact-byte duplicate protection is not proof that
different encodings or two excerpts are distinct recordings.

## Interpret results like an ML engineer

- **Correct at 1:** an accepted result is one of the actual labelled sources.
- **Wrong at 1:** an accepted result is not in the labelled source set.
- **Inconclusive known:** the system refused an accepted result, including
  ambiguous exact matches.
- **Unknown rejected:** no suggestions for an unindexed query.
- **Unknown with suggestions:** the system returned at least one possible
  source for an unindexed query, including ambiguous candidates; report
  this separately from accepted false positives.
- **Multi-source all suggested:** every labelled source appears in the
  candidate list. The exact algorithm can produce up to five suggestions;
  V2.1 currently returns only one candidate. It cannot recover every source
  from a genuinely multi-source query by design.
- **Group-level results:** every query in the same source group must be
  correct/rejected to count the group as fully successful. Do not treat
  repeated clips of the same recording as independent sources.
- **Scope:** compare queries inside the chosen V2 excerpt, outside/partly
  outside it, and queries without source-offset information. This distinguishes
  coverage from retrieval quality.

No score or match constitutes proof of authorship, sample clearance, or
verified sample lineage. The first small dataset is a pilot, not an estimate
of universal song recognition accuracy. Do not choose a threshold based on
this pilot and then present these same clips as an independent holdout. Add
new permitted artists, tracks, devices and unknown sources for a later test.

## Current status

Five local unit/integration tests pass on original synthetic fixtures,
including known excerpts inside and outside V2.1's reference scope, one
silent negative, ambiguity/multiple-source metric semantics, path containment,
explicit query permission, duplicate files, output non-overwrite and no
change to the configured local index. This does not constitute a real audio
benchmark. The user will provide authorized recordings separately. No
production data, database credentials, role changes or app deployment have been
requested by this study.
