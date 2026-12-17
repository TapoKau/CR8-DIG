# Deploy CR8 DIG

This branch prepares the app for deployment. The services are not created or connected automatically. Keep SQLite for local experiments; deploy a dedicated PostgreSQL database for persistent cloud reference data. A public deployment is an experimental portfolio demo, not a commercial song-recognition service.

## 1. Prepare the repository

Review and merge the stacked pull requests in their dependency order, or select the cloud-deployment branch for a preview first. Vercel project settings: framework Vite, root directory `frontend`, build command `npm run build`, output `dist`. Import the GitHub repository at https://vercel.com/new. Record the exact HTTPS frontend origin. Until the API URL is set, discovery actions report that the cloud API is not connected.

## 2. Create a dedicated Supabase project

Use a new project (do not reuse AutoMate or another application database). Review costs and quotas before creating it. From Connect, copy the **session pooler** PostgreSQL URI if direct IPv6 connectivity is unavailable; append `?sslmode=require` or, where a trusted CA is configured, `?sslmode=verify-full`. Use the actual database password only in your local shell environment or Render's secret settings. URL-encode special password characters. Never commit credentials, paste them into chat, or use them in a VITE_ variable.

In Supabase SQL Editor run `migrations/001_cloud_index.sql` as the database owner, or use the cloud admin command below. SQL tables live in the private `cr8dig` schema; public access is revoked and RLS has no public policies. The initial prototype uses a dedicated database owner URI on the server; before broader public use, introduce a least-privilege service role and separate administrative credentials.

## 3. Seed the index

Run these from the repository root in PowerShell. Set secrets privately in your machine (the example shows placeholders only). The initial demo is original synthetic audio, not commercial catalogue recordings.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt
$env:CR8_DIG_MODE = "cloud"
$env:CR8_DIG_ALLOWED_ORIGINS = "https://YOUR-PROJECT.vercel.app"
# Set CR8_DIG_DATABASE_URL privately to the actual PostgreSQL URI.
.\.venv\Scripts\python.exe -m src.cloud_admin init
.\.venv\Scripts\python.exe -m src.cloud_admin seed-demo
```

Optional: migrate an authorized SQLite catalogue, keeping its source unchanged:

```powershell
.\.venv\Scripts\python.exe -m src.cloud_admin migrate-local --source .cr8dig\fingerprints.sqlite3
```

Migration upserts each reference; repeating it is safe but replaces the fingerprints for matching IDs. It transfers metadata and fingerprints, not WAV audio. Keep a backup of the source and avoid writing to it during migration. Clear the database URI and cloud settings from your local environment before unrelated local runs.

## 4. Deploy the API to Render

Connect the same GitHub repository as a Python web service or use `render.yaml`. Review the plan (the recipe selects free, where available, not an authorized purchase). Use repo root, build `pip install -r requirements-cloud.txt`, start `uvicorn src.api.app:app --host 0.0.0.0 --port $PORT`. Configure the following in Render:

| Variable | Purpose |
|---|---|
| CR8_DIG_MODE | cloud |
| CR8_DIG_DATABASE_URL | Supabase connection secret |
| CR8_DIG_ALLOWED_ORIGINS | Exact frontend HTTPS origin(s), comma-separated |
| CR8_DIG_RECOGNITION_PER_MINUTE | 12 global recognition requests per fixed minute |
| CR8_DIG_METADATA_PER_MINUTE | 45 global metadata requests per fixed minute |
| MUSICBRAINZ_CONTACT | Project contact URL |

Open the service HTTPS URL followed by /health and /ready. The first checks the server process; the second verifies database access and reports the number of indexed recordings. The free compute tier may sleep, be slow to wake, or have resource constraints.

## 5. Connect the deployed frontend

In Vercel environment variables set `VITE_API_URL` to the public Render HTTPS origin, no path or trailing query. This is public build-time configuration, not a secret. Apply to the intended preview/production environment and trigger a fresh build. Add only the exact deployment origins to Render's CORS allowlist; update it if the preview origin changes. Do not use wildcard CORS as an access-control mechanism.

## 6. Verify

- Load /ready and /recognition/library; expect two references after seeding.
- Search for J Dilla, select a known track, navigate samples in both directions.
- On your computer generate the authorized demo clip: first revert the local shell to local mode (clear CR8_DIG_MODE and CR8_DIG_DATABASE_URL), then run `python -m src.demo_index`. Upload `.cr8dig/demo/amber_clip.wav`, expect Amber Sequence near 4 seconds. Test an unknown clip too.
- Open the actual HTTPS Vercel URL on a phone. Grant microphone permission, record audio playing on a separate device, identify it, and verify playback/turntable. Mobile browsers cannot generally capture another app's internal audio.
- Retry with an invalid WAV, a big upload, an unapproved origin and a database outage. Check 415/422, 413, CORS rejection, and 503 respectively. Rate-limited requests return 429. Check that server logs do not include credentials/audio.
- Confirm database entries survive restart; verify mobile visual layout and accessibility.

## Limitations before public launch

The global fixed-window cap is intentionally simple and may reject legitimate users during bursts. It is not authentication nor a defence against all denial-of-service attacks. The API processes bounded WAV data in memory; no user audio is persisted by this code. No arbitrary URL downloading or streaming audio extraction is supported. MusicBrainz metadata coverage varies. The indexed catalogue is tiny, and exact fingerprints fail some modified samples. These are prototype deployment safeguards, not a production security review.

Official references: [Vercel Vite](https://vercel.com/docs/frameworks/frontend/vite), [Render FastAPI](https://render.com/docs/deploy-fastapi), [Supabase connection strings](https://supabase.com/docs/guides/database/connecting-to-postgres).
