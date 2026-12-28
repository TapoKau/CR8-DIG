# Deploy CR8 DIG as a limited experimental demo

The configuration and migrations are versioned in this repo. Cloud accounts and
secrets are provisioned separately. Do not publish a public demo until the
runtime-role, certificate and phone smoke checks below pass. No plan purchase
or credentials are implied by this document.

## 1. Frontend and local verification

Review the engineering pull request. Vercel settings: framework Vite, root
directory `frontend`, build command `npm run build`, output `dist`. Import at
https://vercel.com/new and record the exact HTTPS origin. Without a configured
API origin, discovery actions intentionally report that the API is not connected.

If importing the existing Git repository with its root directory unset or `.`
(the repository root), the root-level `vercel.json` explicitly selects Vite,
installs and builds inside `frontend`, and publishes only `frontend/dist`.
This is a fallback for monorepo framework detection; the frontend-only
configuration remains supported. Never follow a FastAPI entrypoint suggestion
on this frontend deployment. The Python API belongs on Render.

If you initially used Vercel Drop, its older upload does not update when GitHub
changes. Connect the existing repository under the project's Git settings, or
use a fresh clone and the Vercel CLI from the repository root. Keep the root
setting blank or `.` for this fallback; use the frontend root setting only
with the nested configuration. Confirm the latest commit is used before retrying.
Avoid uploading the entire local working directory with virtual environments,
private audio, model catalogues, database files or secrets. A Git import from
`main` uses the tracked source files rather than local private files.

The existing OneDrive tree is not required to run a fresh clone. From the
repo root on a Windows machine, execute the local bootstrap:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts\bootstrap.ps1
```

The script creates a venv if required, installs dependencies, runs tests, generates
the original demo audio and builds the frontend. Python 3.12 is recommended
for parity with the cloud runtime; the existing Windows 3.15 requirements remain
available. It never deletes the original OneDrive tree or touches cloud credentials.

## 2. Dedicated Supabase database and verified TLS

For an existing hosted project, first follow the [Supabase CLI setup and migration review gate](../supabase/README.md). Do not reprovision or push the local config before reviewing the hosted state. Linking the CLI alone does not establish runtime connectivity.

Create a new project; do not reuse another application's database. Review
the selected plan, quotas, and network settings yourself before provisioning.
Copy the PostgreSQL direct or session-pooler connection information from Connect.
Download the server root certificate from Database Settings. Use
`sslmode=verify-full&sslrootcert=PATH_TO_CERT` on both admin and runtime URIs.
Verified TLS checks the server identity as well as encrypting the connection.
Percent-encode URI password and file-path characters where necessary.

**Two credentials, two trust boundaries:**

- `CR8_DIG_ADMIN_DATABASE_URL`: only in a private admin shell. Used to
  initialize/migrate the schema and seed authorized reference data.
- `CR8_DIG_DATABASE_URL`: only in Render runtime's secret environment.
  It must belong to a restricted login inheriting the `cr8dig_api` group.
  Do not use the Supabase `postgres` database owner or a service-role API key.

Never paste database passwords in chat, commit them, configure the admin URI
in Render, or use either URI in Vercel/VITE_ variables.

## 3. Initialize and seed privately

### Recommended: interactive setup from a private terminal

Use Python 3.12 and install `requirements-cloud.txt`. From the project root
first run the strictly read-only connectivity check:

```powershell
.\.venv\Scripts\python.exe -m src.provision_cloud --check-only
```

The CR8 DIG project reference and Session pooler host are prefilled. Select the
provider's downloaded root certificate in the file picker; use
`--certificate "C:\path\to\certificate.crt"` for a manually selected file.
If the local Python lacks Tk or a graphical display, enter the full file path
when prompted. For a different project, pass both `--host` and `--project-ref`
from that project's current Session pooler settings. The script validates the
local CA and requests the administrator password with masked input. The
read-only check verifies TLS and the authenticated database identity without
migrating or creating roles. If it fails, share only `FAILED STAGE` and the
fixed diagnostic category/SQLSTATE, not connection strings or passwords.

Only after a successful preflight and explicit approval of the hosted schema,
login and seed changes, run:

```powershell
.\.venv\Scripts\python.exe -m src.provision_cloud --apply
```

This independently repeats the verified-TLS preflight, then requests a
different, saved random runtime password (at least 24 URL-safe characters:
letters, numbers, hyphens, underscores). It applies the existing versioned
migrations, creates the restricted LOGIN role with a SCRAM verifier, verifies
its access and seeds the two procedural references only if the catalogue is
empty. An existing runtime password is never silently reset; rerun with the
same password if needed. If a previous run committed some stages, inspect the
state before retrying; a nonempty catalogue is kept without seeding.
The output contains only a runtime URI **template**, not your credential.
Replace RUNTIME_PASSWORD privately in Render's secret environment; use the
same provider certificate in Render as a secret file named supabase-ca.crt.
Do not capture or share screenshots of any secret settings.

### Alternative: manual private administration

From a Python 3.12 environment, install `requirements-cloud.txt`. Set
`CR8_DIG_ADMIN_DATABASE_URL` privately, with verified TLS and the local
certificate path, then:

```powershell
.\.venv\Scripts\python.exe -m src.cloud_admin init
.\.venv\Scripts\python.exe -m src.cloud_admin seed-demo
```

The command applies migrations 001 and 002 in a transaction and checks schema
version 2. Alternatively execute the migrations in order as the owner during
a planned change. With an existing v1 database, back it up first. The role
migration creates a NOLOGIN group (`cr8dig_api`), read-only catalogue grants
and RLS policies, and one fixed-scope request-budget function.

Create a separate LOGIN role in a trusted administrative session after the
migration. For example in psql:

```sql
CREATE ROLE cr8dig_runtime LOGIN IN ROLE cr8dig_api
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
```

Use psql's interactive `\password cr8dig_runtime` to set a strong unique
password without embedding it in a SQL script. Use the provider's documented
pooler username format for the custom login (not the owner's credentials).
Save the resulting runtime URI only as a server secret. Verify the custom
login against the actual Supabase pooler; a locally tested migration is not
proof of provider-specific permissions.

Optional: migrate authorized metadata/fingerprints from a local SQLite copy:
```powershell
.\.venv\Scripts\python.exe -m src.cloud_admin migrate-local --source .cr8dig\fingerprints.sqlite3
```
This upserts one reference transactionally at a time; duplicate IDs replace
fingerprints. Keep an original backup, and clear the admin URI from the shell
after use. No audio file bytes are migrated.

## 4. Render API service

Use the repo root and `render.yaml`, or configure the Python web service
manually with build `pip install -r requirements-cloud.txt` and start
`uvicorn src.api.app:app --host 0.0.0.0 --port $PORT --no-access-log`.
The recipe selects the available free plan; review cost and quota before creating.
Add the trusted Supabase root certificate as a provider secret file
(`supabase-ca.crt`, path referenced by `sslrootcert` in the URI).
Configure only the following runtime settings:

| Variable | Purpose |
|---|---|
| CR8_DIG_MODE | cloud |
| CR8_DIG_DATABASE_URL | Restricted PostgreSQL login with verified TLS |
| CR8_DIG_ALLOWED_ORIGINS | Exact frontend HTTPS origin(s), comma-separated |
| CR8_DIG_RECOGNITION_PER_MINUTE | 12 global recognition requests per fixed minute |
| CR8_DIG_METADATA_PER_MINUTE | 45 global metadata requests per fixed minute |
| MUSICBRAINZ_CONTACT | Project contact URL |

Do not set CR8_DIG_ADMIN_DATABASE_URL in the runtime environment. The
configuration rejects this and the DB layer additionally rejects owner-level
catalogue permissions. Free compute may have cold starts and resource limits.
The service uses correlation IDs and logs method, route template, HTTP status
and duration; raw query audio and search strings are not logged by app code.

## 5. Vercel

Set `VITE_API_URL` to the public Render HTTPS origin (no path or query).
This is public build-time configuration, not a secret. Apply it to the
intended deploy environment and trigger a rebuild. Update the Render allowlist
if the Vercel preview origin changes. CORS restricts browser origins, not
direct requests from scripts; it is not authentication.

### MusicBrainz outage triage

An HTTP 200 from `/ready` verifies the acoustic index, not the upstream
music metadata service. On an HTTP 503 from `/search` or a recording's
`/samples` endpoint, use the response `X-Request-ID` to find the matching
`provider=musicbrainz` warning in the Render logs. The log records only the
correlation ID, fixed failure category, upstream HTTP status (if known) and
retry interval; it deliberately excludes search terms and raw exceptions.

| Reason | What to check |
| --- | --- |
| `throttled` / `upstream_unavailable` | MusicBrainz rate-limit or service status. Wait for the indicated `Retry-After`. A 503 alone does not prove throttling. |
| `access_denied` | Provider access policy and the configured project contact in the User-Agent. Do not switch IPs to bypass a block. |
| `network` / `timeout` / `transport` | Render outbound network connectivity and provider reachability. |
| `tls` | Certificate trust and the server identity. Never disable TLS verification. |
| `upstream_http` / `invalid_response` | Provider response/status and documented API contract. |

The client spaces upstream requests by at least 1.1 seconds per process,
allows at most one additional attempt for network/timeouts or 502/504 without
a backoff hint, and does not immediately retry 429/503. A shared in-process
cooldown respects Retry-After (seconds or HTTP date, with a one-day safety
cap), including requests for different tracks. Successful cached data remains
usable within its five-minute freshness window. This does not fix a persistent
provider/network block; retry only when the cooldown expires. The per-process
limits are designed for the existing single-worker deployment, not a scaled
fleet. See [MusicBrainz rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting).

Recheck a known search and known recording lookup after deployment; record the
HTTP status and safe category. Do not mark music discovery as working until
both return real metadata. Acoustic recognition uses a separate index and
remains independent of the MusicBrainz service.

## 6. Release gate

- GET /health checks liveness; GET /ready verifies the restricted database
  role, compatible schema and indexed catalogue count. Expected count: 2 after
  seeding. GET /recognition/library confirms the same.
- Search a track and follow its documented sample relationships in both directions.
- Generate local demo WAVs with `python -m src.demo_index` in local mode. Upload
  `.cr8dig/demo/amber_clip.wav`, expect Amber Sequence near +4 seconds.
- Upload an unrelated clip (no match), malformed audio (422), wrong Content-Type
  (415), and oversized payload (413). Check 429 with request cap or concurrent slot.
- Verify blocked cross-origin requests and that the runtime role cannot mutate
  catalogue or inspect the budget table. Verify authenticated TLS against the
  real provider. Restart service and verify references persist.
- Test the actual HTTPS Vercel site on a phone and grant microphone permission;
  play a test reference on another device. Verify controls and visual layout.
- Confirm no credentials, WAV bytes or full search URLs in app logs or frontend
  assets. Provider-level proxy/log retention still needs review.

## Remaining limitations

The global quota can be exhausted by malicious traffic; it is not per-user
authentication, a complete DoS defence, or a production penetration test.
Use a dedicated project, edge rate limits, proper quota/alerting, backup and
restore rehearsals, and service health monitoring before wider launch. The
runtime holds restricted DB credentials, but a compromised service can still
read the reference data. The local PostgreSQL test verifies SQL/role behaviour,
not the provider's TLS chain or pooler. The public recognizer uses exact
fingerprints; the supervised ranker is OFFLINE only. No commercial catalogue
or arbitrary URL downloader is included.

Official reading: [PostgreSQL function security](https://www.postgresql.org/docs/current/sql-createfunction.html),
[Supabase roles](https://supabase.com/docs/guides/database/postgres/roles),
[Supabase verified TLS](https://supabase.com/docs/guides/database/psql),
[Vercel Vite](https://vercel.com/docs/frameworks/frontend/vite),
[Render FastAPI](https://render.com/docs/deploy-fastapi).

### Optional metadata outage resilience

See [metadata resilience study and release gate](METADATA_RESILIENCE.md).
The optional private metadata cache must be provisioned, reviewed and enabled
separately. A branch merge alone does not activate it; do not enable
`CR8_DIG_METADATA_CACHE=1` before the approved migration is present.
