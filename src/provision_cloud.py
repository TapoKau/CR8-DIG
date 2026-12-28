"""Private Supabase setup. Read-only by default; --apply enables provisioning.

Never run as the web service. Passwords are masked, never passed as CLI
arguments, and never included in diagnostics. The public project defaults
are overridable as a pair for an explicitly selected Supabase project.
"""
import argparse
import getpass
import re
import ssl
import sys
import warnings
from pathlib import Path
from urllib.parse import quote, urlencode

import psycopg
from psycopg import sql

from src import cloud_index
from src.acoustic_index import IndexVersionError
from src.cloud_admin import seed_demo
from src.deployment import validate_database_url

DEFAULT_HOST = "aws-1-eu-west-2.pooler.supabase.com"
DEFAULT_PROJECT_REF = "acfuohtefqfnpgpdkscf"
RUNTIME_ROLE = "cr8dig_runtime"
RENDER_CERT_PATH = "/etc/secrets/supabase-ca.crt"


class SetupInputError(ValueError):
    """Fixed, safe operator-facing validation messages."""


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", help="Session pooler hostname (with --project-ref)")
    parser.add_argument("--project-ref", help="Supabase project reference (with --host)")
    parser.add_argument("--certificate", type=Path, help="Downloaded Supabase root CA file")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true",
                      help="Test administrator connection, without changing the database (default)")
    mode.add_argument("--apply", action="store_true",
                      help="Apply the reviewed schema/role changes and seed an empty catalogue")
    args = parser.parse_args(argv)
    if (args.host is None) != (args.project_ref is None):
        parser.error("Provide --host and --project-ref together.")
    args.host = args.host or DEFAULT_HOST
    args.project_ref = args.project_ref or DEFAULT_PROJECT_REF
    return args


def validate_target(host, project_ref):
    if not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", host):
        raise SetupInputError("Use the session pooler's Host field, not a URL.")
    if not re.fullmatch(r"[a-z0-9]{6,40}", project_ref):
        raise SetupInputError("Use the project reference from the session pooler username.")


def validate_runtime_password(password):
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", password):
        raise SetupInputError("Use a random runtime password of 24–128 URL-safe characters.")


def pick_certificate():
    """Use the native file dialog when Tk is available; otherwise prompt."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        return Path(input("Path to downloaded Supabase root certificate: ").strip().strip('"'))
    try:
        root = tk.Tk()
    except tk.TclError:
        return Path(input("Path to downloaded Supabase root certificate: ").strip().strip('"'))
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        downloads = Path.home() / "Downloads"
        selected = filedialog.askopenfilename(
            parent=root, title="Select the root certificate downloaded from Supabase",
            initialdir=str(downloads if downloads.is_dir() else Path.home()),
            filetypes=[("Certificate files", "*.crt *.cer *.pem"), ("All files", "*")],
        )
    finally:
        root.destroy()
    if not selected:
        raise SetupInputError("No certificate selected. Download it from Supabase and retry.")
    return Path(selected)


def validate_certificate(path):
    # Validate locally before requesting any password. A directory, HTML
    # download or invalid certificate cannot pass this preflight.
    try:
        path = path.expanduser().resolve()
        if not path.is_file():
            raise SetupInputError("Select the actual certificate file, not its folder.")
        if not 0 < path.stat().st_size <= 64 * 1024:
            raise SetupInputError("The certificate file is empty or unexpectedly large.")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=str(path))
    except (ssl.SSLError, OSError) as exc:
        raise SetupInputError(
            "Cannot load the root certificate. Download the PEM certificate from Supabase Database Settings."
        ) from exc
    return path


def masked_password(prompt):
    # Fail closed instead of allowing getpass to fall back to echoed input.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning as exc:
            raise SetupInputError("Masked input is unavailable. Run in a private interactive terminal.") from exc


def pooler_url(host, project_ref, role, password, cert_path):
    validate_target(host, project_ref)
    if role not in ("postgres", RUNTIME_ROLE):
        raise SetupInputError("Invalid database role.")
    if not password:
        raise SetupInputError("A database password is required.")
    user = quote(f"{role}.{project_ref}", safe="")
    encoded = quote(password, safe="")
    # libpq uses percent decoding for URI parameters, not HTML form decoding.
    # A space in a Windows path must be %20, not a literal plus sign.
    params = urlencode({"sslmode": "verify-full", "sslrootcert": str(cert_path)}, quote_via=quote)
    return validate_database_url(f"postgresql://{user}:{encoded}@{host}:5432/postgres?{params}")


def admin_preflight(admin_url):
    """Verify the TLS-authenticated connection with a read-only transaction."""
    with psycopg.connect(admin_url, connect_timeout=8, prepare_threshold=None) as db:
        db.read_only = True
        role, database = db.execute("SELECT current_user, current_database()").fetchone()
        if role != "postgres" or database != "postgres":
            raise SetupInputError("Unexpected administrator or database identity.")


def create_runtime_role(admin_url, role, password):
    """Create once, never silently overwrite an existing credential."""
    validate_runtime_password(password)
    with cloud_index.connection(admin_url, admin=True) as db:
        cloud_index.check_schema(db)
        if db.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s",
                      (role,)).fetchone():
            return False
        # libpq creates a salted SCRAM verifier locally; DDL does not contain
        # the plaintext password. The verifier is also sensitive.
        verifier = db.pgconn.encrypt_password(
            password.encode("ascii"), role.encode("ascii"), b"scram-sha-256"
        ).decode("ascii")
        if not verifier.startswith("SCRAM-SHA-256$"):
            raise SetupInputError("PostgreSQL did not generate a SCRAM verifier.")
        db.execute(sql.SQL(
            "CREATE ROLE {} LOGIN IN ROLE cr8dig_api INHERIT "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION PASSWORD {}"
        ).format(sql.Identifier(role), sql.Literal(verifier)))
    return True


def verify_runtime(runtime_url):
    with cloud_index.connection(runtime_url) as db:
        cloud_index.check_schema(db)
        cloud_index.check_runtime_role(db)
        if db.execute("SELECT current_user AS role").fetchone()["role"] != RUNTIME_ROLE:
            raise SetupInputError("Unexpected runtime database identity.")
        return db.execute("SELECT count(*) AS total FROM cr8dig.recordings").fetchone()["total"]


def safe_error(exc):
    """Classify, never echo libpq's error text, SQL, paths or connection URLs.

    Pre-connection failures may lack SQLSTATE, so fixed substring checks are
    helpful. They are deliberately only a best-effort diagnostic category.
    """
    if isinstance(exc, SetupInputError):
        return str(exc)  # Only fixed messages raised by the setup code.
    if isinstance(exc, IndexVersionError):
        return "SCHEMA_OR_ROLE: incompatible schema or restricted role check failed."
    if isinstance(exc, psycopg.Error):
        state = exc.sqlstate or ""
        code = f" (SQLSTATE {state})" if re.fullmatch(r"[0-9A-Z]{5}", state) else ""
        # The original driver message can contain sensitive connection data.
        # Inspect it only in memory; never include it or derived fragments.
        message = str(exc).lower()
        if state.startswith("28") or any(x in message for x in (
                "password authentication failed", "authentication failed",
                "no password supplied", "wrong password", "invalid password")):
            category = "AUTHENTICATION: check the password and selected project/role."
        elif any(x in message for x in ("certificate", "ssl error", "tls error",
                                          "ssl handshake", "ssl connection", "sslmode")):
            category = "TLS: check the trusted Supabase root CA and exact pooler hostname."
        elif "tenant or user not found" in message or "tenant not found" in message:
            category = "POOLER_IDENTITY: verify the current Session pooler host and username."
        elif state == "42501" or "permission denied" in message or "must be superuser" in message:
            category = "PERMISSIONS: check the database administrator privileges for this operation."
        elif state == "57014" or any(x in message for x in (
                "timeout", "timed out", "connection refused", "network is unreachable",
                "could not translate host", "name resolution", "no route to host")) or state.startswith("08"):
            category = "NETWORK_OR_TIMEOUT: check connectivity, pooler endpoint and project availability."
        else:
            category = "DATABASE: PostgreSQL rejected the operation; inspect the stage and SQLSTATE."
        return category + code
    if isinstance(exc, OSError):
        return "LOCAL_FILE: unable to read a required local file."
    return "SETUP: unexpected configuration or processing error; no sensitive details printed."


def main(argv=None):
    args = options(argv)
    if not sys.stdin.isatty():
        sys.exit("Run in a private interactive terminal, not a pipeline or notebook.")
    stage = "local configuration"
    try:
        validate_target(args.host, args.project_ref)
        print(f"Target: {args.project_ref} via {args.host}:5432")
        print("Mode: approved changes (--apply)" if args.apply else "Mode: read-only connection test")
        cert = validate_certificate(args.certificate if args.certificate is not None else pick_certificate())
        print("Root certificate file loaded.")
        stage = "administrator authentication / verified TLS"
        admin_password = masked_password("Supabase postgres database password: ")
        admin_url = pooler_url(args.host, args.project_ref, "postgres", admin_password, cert)
        admin_preflight(admin_url)
        print("PASS: administrator connection authenticated with verified TLS.")
        if not args.apply:
            print("Read-only test complete. No database changes made.")
            return
        stage = "runtime password validation"
        password = masked_password("New random runtime password (or existing runtime password): ")
        validate_runtime_password(password)
        if password == admin_password:
            raise SetupInputError("Use a different password for the restricted login.")
        if password != masked_password("Confirm runtime password: "):
            raise SetupInputError("Runtime passwords did not match.")
        runtime_url = pooler_url(args.host, args.project_ref, RUNTIME_ROLE, password, cert)
        stage = "schema migrations"
        cloud_index.initialise(admin_url)
        print("PASS: schema migration version verified.")
        stage = "restricted runtime login"
        created = create_runtime_role(admin_url, RUNTIME_ROLE, password)
        print("Restricted runtime login created." if created else
              "Runtime login already exists; its password was not changed.")
        stage = "runtime authentication / permissions"
        total = verify_runtime(runtime_url)
        print("Restricted login and catalogue read verified.")
        if total == 0:
            stage = "demo seeding"
            seed_demo(admin_url)
            stage = "final restricted catalogue verification"
            total = verify_runtime(runtime_url)
            print(f"Cloud catalogue: {total} recordings. Demo references seeded.")
        else:
            print(f"Cloud catalogue: {total} recordings. Existing catalogue kept; no seeding performed.")
        template = pooler_url(args.host, args.project_ref, RUNTIME_ROLE, "RUNTIME_PASSWORD", RENDER_CERT_PATH)
        print("Render CR8_DIG_DATABASE_URL template (replace RUNTIME_PASSWORD privately):")
        print(template)
        print("Upload the same certificate to Render as secret file supabase-ca.crt.")
    except (psycopg.Error, IndexVersionError, OSError, ValueError) as exc:
        print(f"FAILED STAGE: {stage}", file=sys.stderr)
        print(safe_error(exc), file=sys.stderr)
        if args.apply:
            print("Earlier successful stages may have committed. If the runtime login exists, "
                  "rerun with its same password; it will not be reset.", file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        sys.exit("Setup cancelled. No credentials printed.")
    except Exception:
        # An unexpected library failure must not print a traceback containing
        # connection arguments or a generated credential.
        print(f"FAILED STAGE: {stage}", file=sys.stderr)
        sys.exit("SETUP: unexpected error; no sensitive details printed.")


if __name__ == "__main__":
    main()
