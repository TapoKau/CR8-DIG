# Supabase development tooling for CR8 DIG

This directory does **not** describe the current hosted project's complete configuration. The generated `config.jsonc` is a local-development template, validated with the pinned CLI. Do not push it to Supabase until the hosted settings have been inspected, the differences reviewed and the owner explicitly approves. It deliberately does not expose the `cr8dig` schema to the Data API or seed any files.

## Set up and link from Windows

From the **repository root**, not `frontend/`, run these in a private PowerShell session:

```powershell
npm ci
npx supabase --version
npx supabase config validate
npx supabase login
npx supabase link --project-ref acfuohtefqfnpgpdkscf
```

The owner completes sign-in in the browser and any password prompts privately. The link establishes project metadata locally; it is not approval to change tables, policies, roles, settings or deployed functions. Local CLI link state and credentials must not be committed. The Docker-backed stack is optional and is not needed for this hosted path.

The official installation command for the developer plugin is `npx plugins add supabase-community/supabase-plugin --yes`. If the repository cannot be retrieved, `.codex/config.toml` provides the documented project-scoped, read-only MCP fallback. Reopen a trusted checkout in Codex after updating the configuration. The first authenticated MCP connection requires a browser sign-in; no credentials belong in the configuration. If needed, run `codex mcp login supabase` from the trusted checkout. This is a developer inspection tool, **not** part of the deployed app, and may not be available in every managed Codex session.

## Database ownership and migration gate

The existing, tested Python migration path is still `migrations/001_cloud_index.sql` and `migrations/002_runtime_role.sql`. `src/cloud_index.py` reads these files. The hosted database may already contain those objects because the owner previously applied SQL manually. Do not duplicate them into `supabase/migrations/`, reset the hosted database, or assume Supabase CLI migration history matches the Python schema version.

1. Authenticate and link. Inspect only schema/role/policy metadata and a bounded count (or a few non-sensitive recording metadata rows); do not export fingerprint hashes or unrelated application data. Confirm `cr8dig.schema_version` is compatible with the app, and that the project is dedicated to CR8 DIG.
2. If hosted history requires a baseline, explain the exact effects and ask the owner for approval before `npx supabase db pull --yes --remote`. That command changes the hosted migration ledger as well as writing local migration files. Review the scope; include the private `cr8dig` schema explicitly when appropriate. Preserve the original Python migrations until the paths have been reconciled and tested. A read-only metadata inspection is not a baseline operation.
3. Only after the baseline is reconciled, use `npx supabase migration new <name>` for new hosted changes, review the SQL, test on a disposable database and inspect `npx supabase db push --dry-run --skip-vault --remote`. Wait for explicit approval of the actual change before any `db push --yes --remote`. Avoid `--include-all`, seed/role imports or vault changes unless specifically reviewed and approved. Do not push the generated local config or functions without separate review and approval.
4. For an eventual local-first workflow, use Docker and inspect the remote baseline before generating declarative schemas; keep `supabase/schemas/` and migration history in sync. Do not import hosted data or credentials into a local stack.

### Hosted metadata migration record

On 28 December 2026 the approved optional metadata cache was applied using the
Supabase connector. Hosted migration version
`20261228155856_cr8dig_metadata_cache` is mirrored exactly in
[`supabase/migrations/20261228155856_cr8dig_metadata_cache.sql`](migrations/20261228155856_cr8dig_metadata_cache.sql).
The older acoustic migrations remain separately under `migrations/` and were
not re-applied or entered into migration history. **This is not a complete
fresh-database baseline.** Do not run CLI reset, push or pull until the historic
schema/role baseline is reconciled with explicit approval. See
[the metadata release record](../docs/METADATA_RESILIENCE.md).

## Application connection

CR8 DIG's React/Vite frontend calls the Python FastAPI API, which uses a restricted PostgreSQL runtime login over a verified TLS session pooler via psycopg. The catalogue is intentionally inaccessible to `anon` or browser clients. A public Supabase URL, publishable key and JWKS URL are useful for later Auth/Data API features, not for giving the frontend access to private fingerprints. No anonymous `todos` probe is necessary when the existing catalogue is available. If the catalogue is absent, stop and request a schema/setup decision instead of creating a public table.

Follow [CLOUD_DEPLOYMENT.md](../docs/CLOUD_DEPLOYMENT.md) for private provisioning. Run `python -m src.provision_cloud --check-only` for a read-only administrator TLS connection test. The project and host are prefilled; a file picker selects the downloaded CA. **Do not run `python -m src.provision_cloud --apply` until the owner approves the proposed hosted role/migration/seed changes.** If an existing restricted login is already usable, perform a read-only catalogue test first instead. The provisioner requests passwords in masked local prompts, checks the trusted CA, and never prints the credential. Save the runtime credential only in the local operator's private secret store and Render. Never configure the administrator DSN in the API process. The owner can enter/reset credentials via [Database Settings](https://supabase.com/dashboard/project/acfuohtefqfnpgpdkscf/database/settings); no service-role key is needed for the current recognition path.

In a new checkout, create an ignored root `.env.local` from the runtime placeholders below, only if it does not already exist. Do not overwrite or inspect prior secret files. The current Python app consumes process environment variables (or Render secrets), not arbitrary dotenv files; this file is a private setup template, not automatic activation.

```dotenv
CR8_DIG_MODE=cloud
CR8_DIG_DATABASE_URL=
CR8_DIG_ALLOWED_ORIGINS=
```

For optional future Auth integrations use the project's public identifiers (`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_JWKS_URL`) in a private local configuration. Never copy secret database or service-role credentials into `VITE_` variables. Set `VITE_API_URL` in Vercel **after** the Render endpoint passes its health/readiness checks, then rebuild. To test the actual API, call `/health`, `/ready`, `/recognition/library`, and use the authorized synthetic demo clip after seeding approval. The presence of a CLI link or a valid config does not prove a live application connection.

Official references: [Supabase CLI](https://supabase.com/docs/guides/local-development/cli/getting-started), [MCP](https://supabase.com/docs/guides/ai-tools/mcp), [Postgres connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres).
