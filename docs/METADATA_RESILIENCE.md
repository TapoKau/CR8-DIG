# Engineering study: resilient sample discovery

## Incident

On 28 December 2026, Render application logs showed two independent search failures at 16:52:46 and 17:11:18 SAST, on different service instances:

```
provider=musicbrainz reason=timeout upstream_status=None retry_after=15
```

The previous log schema grouped connection and read timeouts together. No provider
HTTP status was received by the client. This does **not** establish whether
MusicBrainz was globally down, rate limiting or unreachable specifically from
Render. Readiness and synthetic audio recognition both recorded HTTP 200; changing
database credentials would not address the observed provider failure.

New instrumentation distinguishes `connect_timeout` and `read_timeout` when
Requests exposes those exception types, while retaining `timeout` or `network`
for less specific failures. It still logs only fixed error categories, status,
retry interval and generated request ID, not raw exceptions, query URLs or secrets.
TLS verification and the existing request spacing/retry/cooldown remain intact.

## Architecture

```
Client -> FastAPI -> existing rate budget and semaphore -> MusicBrainz
                          |                           |
                          | failed classified request | successful relationship lookup
                          v                           v
                 Read bounded snapshot      store_snapshot(UUID, JSONB)
                          |                           |
                          +---- private PostgreSQL metadata cache
```

- **Write-through**: successful focal relationship lookups populate the cache.
  Search queries and raw provider payloads are never inserted. A successful live
  response still succeeds if the optional cache cannot be written.
- **Degraded reads**: if the upstream emits a classified unavailable error,
  try the cache. A cache miss or failure retains HTTP 503 and Retry-After.
  A legitimate live 404 is not replaced with older cache data. Live search
  success, including zero results, remains authoritative.
- **Evidence graph**: if a cached focal A samples B, B's known later uses include
  A. Conversely, if C samples A, C's known original sources include A. A full
  cached focal lookup takes precedence over reciprocal subsets. Source edges
  are documented MusicBrainz metadata, not predictions or acoustic matches.
- **Privacy**: query text is a transient SQL parameter for literal matching,
  not persisted as an analytics key. No raw query, recording audio, user ID,
  IP, fingerprint or credential is intentionally stored in this cache. Database
  operator logging policy is independent of application cache storage.
- **UI**: cached results disclose their oldest evidence date and coverage.
  Empty groups in a cache subset are not proof the song has no other samples.
  Search uses a literal case-insensitive title/artist substring, not the full
  MusicBrainz query language, so fallback results can be incomplete.

## Why these limits?

| Setting | Reason | Trade-off |
|---|---|---|
| 200 focal snapshots | Bound table cardinality on a small deployment | Not a comprehensive music catalogue |
| 100 linked recordings and 64 KiB JSON per snapshot | Bound per-write size | Oversized live results still display but are not cached |
| 30-day validity | Limit stale edges | Extended outages eventually become cache misses |
| 5-minute identical-document refresh threshold | Avoid repeatedly updating unchanged evidence | Timestamp reflects a successful lookup, possibly the existing 5-minute process cache |
| 25 returned search rows (existing API cap) | Avoid large response bodies | No exhaustive cached search |
| 5-second DB statement timeout (existing) | Bound individual DB statements | A slow cache may miss and return original error |

The migration uses a separate private `cr8dig_metadata` schema. The existing
fingerprint schema version stays at 2; this is an independent optional capability.
The dedicated runtime role has SELECT + RLS, no direct INSERT/UPDATE/DELETE/DDL.
A fixed-schema SECURITY DEFINER routine validates payload size and structure,
uses server timestamps, serializes cache eviction with a transaction advisory
lock and caps the row count. The trusted app validates/whitelists track fields
and reconstructs artwork URLs from UUIDs; the DB is not an independent verifier
of MusicBrainz facts. A compromised runtime credential could still poison or
evict the bounded metadata cache, but cannot use this routine to write
fingerprints, create arbitrary tables or execute dynamic client-provided SQL.
The cache does not grant browser, anon or authenticated access.

### ML distinction

This feature is a data availability improvement, not a trained model.
Graph traversal inverts documented edges; the acoustic engine still compares
fingerprints only against its indexed references. Superset coverage, real-song
recognition and sample transformations are separate future evaluation tasks.

## Release gate (do not perform automatically)

1. Review this PR and wait for CI, including the disposable PostgreSQL test.
2. Confirm the existing hosted schema and migration history using read-only
   inspection. Preserve the existing Python migration path and reconcile the
   Supabase CLI baseline **only after separate approval** as documented in
   `supabase/README.md`. The new SQL file is not automatically applied.
3. Explicitly approve the hosted SQL change: create private schema/table/RLS
   and one bounded function (`supabase/migrations/20261228155856_cr8dig_metadata_cache.sql`). Copy/review
   this SQL as a new Supabase migration after the remote baseline is reconciled,
   preview with the CLI dry-run, and approve the actual push. Applying the
   SQL with an owner transaction through the established private admin migration
   workflow is an alternative only if explicitly approved; don't apply both.
   Do not expose the schema through the Data API, config push or edge functions.
4. Decide whether to populate the optional historical capture in
   `scripts/seed_metadata_capture.sql`. This is **not** an automatic migration.
   It contains only the user's successful 17 December 2026 MusicBrainz CLI
   recording and relationship output (date-only, not independently reverified
   today), expires naturally after 30 days, refuses to overwrite an existing
   row and skips when the cache is full. Prefer an independently successful
   current MusicBrainz lookup if available. A fresh cache starts empty.
5. After review, merge and release the API/frontend, then separately approve
   adding `CR8_DIG_METADATA_CACHE=1` to Render and redeploying. The flag is
   disabled by default and requires cloud mode. No administrator credential
   belongs in Render. If the migration is missing, the optional cache fails
   closed without taking down live metadata/recognition endpoints.
6. Confirm HTTP 200 /health and /ready, the existing synthetic match, a
   successful live metadata lookup or a clearly-labelled cached hit,
   reverse traversal, and an uncached search's controlled 503 during downtime.
   Inspect Render warning logs for the more specific reason. Confirm mobile
   UX. These are production verification steps, not claims of current success.

If MusicBrainz responds from the operator's private machine, an optional
read-only preview is possible from the repo's Python environment:

```powershell
.\.venv\Scripts\python.exe -m src.metadata_admin 567671b0-53f8-4314-91bc-fae87cd0197b
```

After approval of a cache write, run the same command with `--apply` in a
private shell configured with the existing verified-TLS **runtime** DSN,
`CR8_DIG_MODE=cloud`, explicit allowed origins and `CR8_DIG_METADATA_CACHE=1`.
Do not paste passwords into chat or store them in source control. The command
fetches metadata only, not song audio, and defaults to read-only mode.

### Rollback

Disable the cache flag and redeploy the known-good release if necessary.
The independent private snapshot table can remain unused; dropping it would
delete historical evidence and needs separate approval. No fingerprint
index rebuild or database password reset is necessary for cache rollback.

## Hosted provisioning record — 28 December 2026

The owner approved the additive cache release and historical metadata seed.
The connected Supabase administration tool applied the exact SQL validated in
disposable PostgreSQL CI (no CLI dry-run was possible in the unauthenticated
executor). The remote migration ledger assigned `20261228155856_cr8dig_metadata_cache`;
the versioned file under `supabase/migrations/` is now the sole canonical
file and is read by the integration test. No baseline pull, ledger repair,
existing schema modification, or configuration push was performed.

Read-only before/after checks confirmed acoustic schema version 2 and two indexed
reference recordings, RLS enabled on the new private cache, runtime SELECT and
the narrow write function only, no direct writes/DDL, and no cache access for
anon, authenticated or service_role. The approved historical SQL capture inserted
one snapshot dated 17 December 2026 with one source and one later use; it was
not independently refreshed and is eligible for reads only through its 30-day
retention period. The security advisor returned no findings for the new cache.
Existing INFO notices for the private request budget and an existing public table
were not modified.

Release activation is a service-level, non-secret opt-in
`CR8_DIG_METADATA_CACHE=1` on the existing Render backend. It is deliberately not
hard-coded into the Blueprint so new environments cannot activate it before
their own approved migration. The feature remains off by default in code.
The original `cr8dig` schema was provisioned outside the CLI migration ledger;
do not use CLI reset, push, or pull against the hosted database until baseline
reconciliation is explicitly approved and tested.
