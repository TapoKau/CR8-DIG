# Engineering notes: release boundary and ML experiment

This is a design/implementation review rather than a claim of production readiness.
The React UX is unchanged; this iteration focuses on the reliability, security and
scientific validity of the system behind it.

## System boundary

```
User / microphone / authorized clip
   -> HTTPS Vercel (untrusted browser input)
   -> FastAPI (validate, enforce bounded work, exact match, JSON)
      -> MusicBrainz (external metadata; timeout, cache, backpressure)
      -> PostgreSQL (restricted runtime role: read catalogue, reserve budget)
Admin shell -> migration/seed CLI -> PostgreSQL owner only (separate trust boundary)
Researchers -> authorized WAVs -> offline chroma feature/model/evaluation artifacts
```

Do not conflate documented sample edges, exact acoustic recognition and learned
candidate retrieval. They produce different evidence, and inability to find an
edge or a match does not prove a sample does not exist.

## Architecture decisions

| Decision | Rationale | Trade-off |
|---|---|---|
| Keep SQLite local; PostgreSQL in cloud | Portable experiments and persistent hosted storage share one scoring implementation | Need to test both storage backends and separate schema migrations |
| Restricted runtime, private admin CLI | Limit blast radius of compromised API credentials; no public indexing operation | More setup (role, certificate, migration) |
| Verified TLS and explicit exact CORS origins | Authenticate DB server; restrict browser cross-origin use | Certificates/origins must match provider configuration |
| Atomic database request budget | Across process instances, reserve before expensive work; no personal identity stored | Shared quota can be exhausted; fixed windows allow bursts at boundaries |
| Bounded work slots | Limit concurrent FFT requests, metadata queue and diagnostic DB calls | Legitimate requests can receive 429; retry-after and UI status matter |
| Privacy-safe request logs | Correlation ID, bounded route name, status, duration help triage without recording searched titles or raw clips | Provider proxy and error logs must be reviewed independently |
| Research ranker isolated from serving | Evaluate before release; maintain existing contract | No learned matches in the deployed demo yet |

## Annotated code: data flow and trust boundaries

- `src/api/app.py` — HTTP boundary: reject wrong media type, overlong data,
  enforce time and concurrency limits; move CPU-intensive work off event loop.
  Correlation IDs are generated on the server; log route templates, not request URLs.
  Errors return sanitized messages and 429 has a Retry-After header.
- `src/deployment.py` — fail closed at runtime startup on invalid environment,
  duplicated/overridden connection options, missing verified TLS, or admin DSN.
  The database URL is excluded from dataclass repr to reduce accidental disclosure.
- `migrations/002_runtime_role.sql` — NOLOGIN privilege group and SELECT-only
  grants plus RLS policies. The security-definer function is the narrow exception:
  it validates scope and limit, qualifies table names, fixes search_path and
  removes public EXECUTE immediately in the migration transaction.
- `src/cloud_index.py` — parameter binding avoids interpolation of user values
  in SQL; check version and runtime privileges before reading. Recognition sees
  a repeatable-read snapshot; administering a reference replaces its hashes
  in a transaction. The database counter uses an atomic upsert.
- `src/reference_store.py` — adapter hides which database supplies evidence;
  normalizes storage failures without exposing credentials, SQL or tracebacks.
- `src/cloud_admin.py` — operator CLI uses separate verified TLS admin credentials.
  No API route exposes registration, migration or schema operations.
- `src/ml_features.py` — DSP feature extractor: chroma is 12 pitch classes,
  soft bin weighting, time pooling, L2 normalization, pitch rotations and
  tempo alignment. Extract seven interpretable evidence values per reference.
- `src/ml_experiment.py` — train standardized logistic regression on candidate
  pairs; freeze learned parameters before calibration and test. Calibrate
  score/margin rejection on different original sources; compare with exact
  fingerprinting on the same previously unused source library. No pickled model
  loads or automatic rollout.

Comments explain intent and trade-offs, not every obvious Python statement.

## Threat model

Protected assets: admin credentials, runtime credentials, labelled reference
catalogue, query privacy, availability and integrity of results.

| Threat | Implemented control | Remaining risk |
|---|---|---|
| Owner key placed in web runtime | Separate DSNs and role validation; reject admin env | Operator must provision real restricted role, rotate secrets and restrict other schemas |
| SQL injection or catalogue tampering | Parameter binding, RLS, read-only runtime grants, no public write endpoint | Compromised runtime can read indexed data; validate provider grants |
| Resource exhaustion / slow uploads | 4 MB, 3–15 s, upload timeout, bounded slots, database budget, SQL timeouts | Global budgets are not per-user quotas; edge throttling and monitoring needed |
| Browser cross-origin misuse | Exact HTTPS origins; no credential cookies; no wildcard | Non-browser callers can still reach a public demo |
| Credential interception | Verified PostgreSQL TLS (hostname and CA) | Actual cloud trust chain and pooler must be verified |
| False identification | Evidence threshold; unknown and ambiguous outcomes; offline holdout evaluation | Small synthetic experiments cannot establish real-world precision |
| Query data exposure | PCM bytes handled in memory; no saved audio; no app access URLs | Provider network logs/retention and consent still need review |

## How we tested it

The Python tests include deterministic signals, altered clips, empty and
ambiguous matching, malicious/invalid uploads, service failures, configuration,
SQLite and PostgreSQL parity, and metadata direction. The PostgreSQL test
actually runs migrations, creates a dedicated restricted login, verifies an
HTTP recognition request, tests catalogue writes/DDL/budget reads are denied,
and makes eight concurrent budget reservations expecting exactly three.
The opt-in integration test refuses non-loopback/non-test database names.
The CI configuration uses a disposable PostgreSQL service, not a cloud secret.

Validation in local engineering environment: Python 3.12.16, PostgreSQL 17.12,
Node 24; 67 Python tests including the database integration passed. Frontend
production build and lint completed. This does not guarantee a deployed
Supabase pooler or phone microphone works. Re-run CI and cloud smoke tests.

## ML research: why a learned ranker rather than a neural net immediately?

Exact hashes fail when the pair's time/frequency coordinates change. Chroma
reduces octave dependence; align across semitone shifts and three plausible
speed factors. Find whole-clip matches and local pieces to help with chops or
loops. A supervised logistic regression learns how to combine the seven
evidence values. It uses a standardizer fitted only on training pairs; labels
are whether the candidate and query share the source recording.

We intentionally reused the old *evaluation* split only for calibration, and
reserved new source/noise seeds for a third test. This prevents treating a
previously inspected result as a final test. Scores are decision-function
values (log odds under a weighted model), not calibrated probabilities.
No commercial songs, neural embeddings, or external pretrained models were
used. Four reference tracks per split is tiny and all come from one synthesis
recipe; candidate cost grows linearly with the index. Validate on new licensed
or self-recorded music styles and real acoustic recordings before rollout.

See [the recorded holdout report](../reports/ml_ranker_v1.md). To reproduce:

```powershell
.\.venv\Scripts\python.exe -m src.sample_dataset
.\.venv\Scripts\python.exe -m src.ml_experiment
```

Generated WAVs, learned numeric parameters and predictions stay in .cr8dig/.
Do not tune the model on this holdout. Record a new source-disjoint final test
for future versions. CI tests feature logic and split controls, not the full
research experiment; run the experiment separately.

## Release decision

Keep the exact matcher as the default. An optional, bounded experimental ML search
is now described in [ML runtime integration](ML_RUNTIME.md); it is not a production
release decision. A cloud demo requires verified
TLS, provider role/permissions, actual hosting connections, seed data,
monitoring, quota review and phone checks. Once the learned method is validated
on a substantially larger authorized dataset, explore a two-stage retrieval
index (approximate nearest candidate retrieval, then alignment and rejection).
One good synthetic benchmark is a research result, not a deployment decision.
