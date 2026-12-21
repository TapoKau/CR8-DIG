"""Private, interactive Supabase setup -- never run in the web service.

Creates a separate runtime login, verifies its real permissions over TLS and
seeds the two procedural reference recordings. Secrets are collected using
getpass and never written to files, logs, shell history or printed output.
"""
import getpass
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

import psycopg
from psycopg import sql

from src import cloud_index
from src.acoustic_index import IndexVersionError
from src.cloud_admin import seed_demo
from src.deployment import validate_database_url

RUNTIME_ROLE = "cr8dig_runtime"
RENDER_CERT_PATH = "/etc/secrets/supabase-ca.crt"


def validate_target(host, project_ref):
    # Only Supabase's documented session-pooler host pattern is accepted.
    # Validate before prompting for the database password.
    if not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", host):
        raise ValueError("Use the session pooler's Host field, not a URL.")
    if not re.fullmatch(r"[a-z0-9]{6,40}", project_ref):
        raise ValueError("Use the project reference from the session pooler username.")


def validate_runtime_password(password):
    # URL-safe password-manager-generated random text. This makes copying
    # the secret into the Render URI template unambiguous.
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", password):
        raise ValueError("Use a new random runtime password of 24–128 URL-safe characters.")


def pooler_url(host, project_ref, role, password, cert_path):
    validate_target(host, project_ref)
    if role not in ("postgres", RUNTIME_ROLE):
        raise ValueError("Invalid database role.")
    if not password:
        raise ValueError("A database password is required.")
    user = quote(f"{role}.{project_ref}", safe="")
    encoded = quote(password, safe="")
    params = urlencode({"sslmode": "verify-full", "sslrootcert": str(cert_path)})
    return validate_database_url(f"postgresql://{user}:{encoded}@{host}:5432/postgres?{params}")


def create_runtime_role(admin_url, role, password):
    """Create once, never silently overwrite an existing credential."""
    validate_runtime_password(password)
    with cloud_index.connection(admin_url, admin=True) as db:
        cloud_index.check_schema(db)
        if db.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s",
                      (role,)).fetchone():
            return False
        # libpq creates a salted SCRAM verifier locally. The DDL does not
        # contain the plaintext password; the verifier is also sensitive.
        verifier = db.pgconn.encrypt_password(
            password.encode("ascii"), role.encode("ascii"), b"scram-sha-256"
        ).decode("ascii")
        if not verifier.startswith("SCRAM-SHA-256$"):
            raise ValueError("PostgreSQL did not generate a SCRAM verifier.")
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
            raise ValueError("Unexpected runtime database identity.")
        # The connection URI enforces host verification. This extra query
        # confirms the role can read the private catalogue through the pooler.
        return db.execute("SELECT count(*) AS total FROM cr8dig.recordings").fetchone()["total"]


def main():
    if not sys.stdin.isatty():
        sys.exit("Run in an interactive private terminal, not a pipeline or notebook.")
    try:
        host = input("Supabase Session pooler host (hostname only): ").strip().lower()
        project_ref = input("Project reference (the part after postgres. in User): ").strip()
        validate_target(host, project_ref)
        cert = Path(input("Path to downloaded server root certificate: ").strip().strip('"')).expanduser().resolve()
        if not cert.is_file():
            raise ValueError("Certificate file not found.")
        if cert.stat().st_size > 64 * 1024:
            raise ValueError("Unexpectedly large certificate file.")
        admin_password = getpass.getpass("Supabase postgres database password: ")
        password = getpass.getpass("New random runtime password (or existing runtime password): ")
        validate_runtime_password(password)
        if password == admin_password:
            raise ValueError("Use a different password for the restricted login.")
        if password != getpass.getpass("Confirm runtime password: "):
            raise ValueError("Runtime passwords did not match.")
        admin_url = pooler_url(host, project_ref, "postgres", admin_password, cert)
        runtime_url = pooler_url(host, project_ref, RUNTIME_ROLE, password, cert)
        print("Connecting to the dedicated database with verified TLS...")
        cloud_index.initialise(admin_url)
        created = create_runtime_role(admin_url, RUNTIME_ROLE, password)
        print("Restricted runtime login created." if created else
              "Runtime login already exists; its password was not changed.")
        verify_runtime(runtime_url)
        print("Restricted login and catalogue read verified.")
        seed_demo(admin_url)
        total = verify_runtime(runtime_url)
        print(f"Cloud catalogue: {total} recordings. Demo references seeded.")
        # No real password is printed. The user fills in their saved runtime
        # password in Render's secret environment, not in a Git repository.
        template = pooler_url(host, project_ref, RUNTIME_ROLE, "RUNTIME_PASSWORD", RENDER_CERT_PATH)
        print("Render CR8_DIG_DATABASE_URL template (replace RUNTIME_PASSWORD privately):")
        print(template)
        print("Upload the same certificate to Render as secret file supabase-ca.crt.")
    except (psycopg.Error, IndexVersionError, OSError):
        sys.exit("Database setup failed. Check host, certificate, passwords and migration permissions. "
                 "If the login was created, rerun with the same runtime password; it will not be reset.")
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
