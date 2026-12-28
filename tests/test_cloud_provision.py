"""Provisioning input, privacy and stage-control tests. No hosted calls."""
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from unittest.mock import Mock, MagicMock

import psycopg
from psycopg.conninfo import conninfo_to_dict
import pytest

from src import provision_cloud as setup
from src.acoustic_index import IndexVersionError
from src.provision_cloud import pooler_url, validate_target, validate_runtime_password


@pytest.mark.parametrize("host", ["example.com", "aws-0.pooler.supabase.com.evil.com",
                                  "https://aws-0.pooler.supabase.com", "aws-0.pooler.supabase.com:6543"])
def test_non_provider_host_rejected(host):
    with pytest.raises(ValueError):
        validate_target(host, "abcdef1234567890abcd")


@pytest.mark.parametrize("password", ["short", "x" * 23, "abc!" * 10, "x" * 129])
def test_runtime_password_format(password):
    with pytest.raises(ValueError):
        validate_runtime_password(password)


@pytest.mark.parametrize("certificate", ["C:/My Certificates/root.crt",
                                         r"C:\Users\Tshep\Downloads\root (1)+CA.crt"])
def test_pooler_uri_encodes_credentials_and_certificate_path(certificate):
    password = "secret@with:/# chars"
    url = pooler_url("aws-0-eu-west-1.pooler.supabase.com", "abcdef1234567890abcd",
                     "postgres", password, certificate)
    parsed = urlsplit(url)
    assert unquote(parsed.password) == password
    assert parsed.username == "postgres.abcdef1234567890abcd"
    assert parsed.port == 5432
    assert parse_qs(parsed.query) == {"sslmode": ["verify-full"], "sslrootcert": [certificate]}
    # Test the *actual* libpq URI decoder, not just Python's form decoder.
    resolved = conninfo_to_dict(url)
    assert resolved["sslrootcert"] == certificate
    assert resolved["password"] == password
    assert resolved["sslmode"] == "verify-full"


def test_runtime_uri_uses_custom_pooler_identity():
    p = urlsplit(pooler_url("aws-0-eu-west-1.pooler.supabase.com", "abcdef1234567890abcd",
                           "cr8dig_runtime", "A" * 32, "/etc/secrets/supabase-ca.crt"))
    assert p.username == "cr8dig_runtime.abcdef1234567890abcd"


def test_target_defaults_and_explicit_apply():
    args = setup.options([])
    assert args.host == setup.DEFAULT_HOST
    assert args.project_ref == setup.DEFAULT_PROJECT_REF
    assert not args.apply
    assert setup.options(["--apply"]).apply
    with pytest.raises(SystemExit):
        setup.options(["--host", "aws-0.pooler.supabase.com"])
    with pytest.raises(SystemExit):
        setup.options(["--apply", "--check-only"])


def test_local_certificate_preflight_rejects_folder_or_invalid(tmp_path):
    with pytest.raises(setup.SetupInputError, match="actual certificate file"):
        setup.validate_certificate(tmp_path)
    bogus = tmp_path / "fake.crt"
    bogus.write_text("not a CA")
    with pytest.raises(setup.SetupInputError, match="Cannot load the root certificate"):
        setup.validate_certificate(bogus)


def test_preflight_uses_readonly_transaction(monkeypatch):
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.execute.return_value.fetchone.return_value = ("postgres", "postgres")
    connect = Mock(return_value=conn)
    monkeypatch.setattr(setup.psycopg, "connect", connect)
    setup.admin_preflight("test-dsn-not-a-real-database")
    assert conn.read_only is True
    conn.execute.assert_called_once_with("SELECT current_user, current_database()")
    assert connect.call_args.kwargs["connect_timeout"] == 8


@pytest.mark.parametrize("error,category", [
    (psycopg.OperationalError("password authentication failed; private-password"), "AUTHENTICATION"),
    (psycopg.OperationalError("SSL error: certificate verify failed; private-password"), "TLS"),
    (psycopg.OperationalError("root certificate file does not exist; private-password"), "TLS"),
    (psycopg.OperationalError("tenant or user not found; private-password"), "POOLER_IDENTITY"),
    (psycopg.errors.InsufficientPrivilege("permission denied; private-password"), "PERMISSIONS"),
    (psycopg.OperationalError("connection timed out; private-password"), "NETWORK_OR_TIMEOUT"),
    (psycopg.Error("unknown database error; private-password"), "DATABASE"),
    (IndexVersionError("private-password"), "SCHEMA_OR_ROLE"),
    (ValueError("postgresql://admin:private-password@private.invalid"), "SETUP"),
    (OSError("private-password"), "LOCAL_FILE"),
])
def test_diagnostics_never_echo_raw_exception(error, category):
    result = setup.safe_error(error)
    assert result.startswith(category)
    assert "private-password" not in result
    assert "postgresql://" not in result


@pytest.fixture
def private_setup(monkeypatch):
    monkeypatch.setattr(setup.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(setup, "pick_certificate", Mock(return_value=Path("trusted.crt")))
    monkeypatch.setattr(setup, "validate_certificate", Mock(return_value=Path("trusted.crt")))
    password = Mock(return_value="private-admin-password")
    monkeypatch.setattr(setup, "masked_password", password)
    preflight = Mock()
    initialise = Mock()
    create = Mock(return_value=True)
    verify = Mock(return_value=0)
    seed = Mock()
    monkeypatch.setattr(setup, "admin_preflight", preflight)
    monkeypatch.setattr(setup.cloud_index, "initialise", initialise)
    monkeypatch.setattr(setup, "create_runtime_role", create)
    monkeypatch.setattr(setup, "verify_runtime", verify)
    monkeypatch.setattr(setup, "seed_demo", seed)
    return password, preflight, initialise, create, verify, seed


@pytest.mark.parametrize("argv", [[], ["--check-only"]])
def test_check_only_never_mutates_and_only_asks_admin_password(private_setup, capsys, argv):
    password, preflight, initialise, create, verify, seed = private_setup
    setup.main(argv)
    password.assert_called_once()
    preflight.assert_called_once()
    for mutation in (initialise, create, verify, seed):
        mutation.assert_not_called()
    output = capsys.readouterr()
    assert "Read-only test complete" in output.out
    assert "private-admin-password" not in output.out + output.err


def test_preflight_failure_stops_before_migrations_or_runtime_prompt(private_setup, capsys):
    password, preflight, initialise, create, verify, seed = private_setup
    preflight.side_effect = psycopg.OperationalError("password authentication failed; private-admin-password")
    with pytest.raises(SystemExit) as exc:
        setup.main(["--apply"])
    assert exc.value.code == 1
    password.assert_called_once()
    for mutation in (initialise, create, verify, seed):
        mutation.assert_not_called()
    output = capsys.readouterr()
    assert "FAILED STAGE: administrator authentication / verified TLS" in output.err
    assert "AUTHENTICATION" in output.err
    assert "private-admin-password" not in output.out + output.err


def test_apply_migration_failure_reports_stage_and_hides_error(private_setup, capsys):
    password, preflight, initialise, create, verify, seed = private_setup
    password.side_effect = ["private-admin-password", "x" * 32, "x" * 32]
    initialise.side_effect = psycopg.errors.InsufficientPrivilege("permission denied; private-admin-password")
    with pytest.raises(SystemExit):
        setup.main(["--apply"])
    preflight.assert_called_once()
    initialise.assert_called_once()
    create.assert_not_called()
    seed.assert_not_called()
    result = capsys.readouterr()
    assert "FAILED STAGE: schema migrations" in result.err and "PERMISSIONS" in result.err
    assert "private-admin-password" not in result.out + result.err


@pytest.mark.parametrize("existing", [0, 3])
def test_apply_seeds_only_empty_catalogue(private_setup, capsys, existing):
    password, preflight, initialise, create, verify, seed = private_setup
    password.side_effect = ["private-admin-password", "x" * 32, "x" * 32]
    verify.side_effect = [0, 2] if existing == 0 else [existing]
    setup.main(["--apply"])
    initialise.assert_called_once()
    create.assert_called_once()
    if existing == 0:
        seed.assert_called_once()
    else:
        seed.assert_not_called()
    result = capsys.readouterr()
    assert "RUNTIME_PASSWORD" in result.out
    assert "private-admin-password" not in result.out + result.err
    assert "x" * 32 not in result.out + result.err


def test_unexpected_error_does_not_reveal_traceback(private_setup, capsys):
    password, preflight, initialise, create, verify, seed = private_setup
    preflight.side_effect = RuntimeError("private-admin-password")
    with pytest.raises(SystemExit):
        setup.main(["--check-only"])
    assert "private-admin-password" not in capsys.readouterr().err
    initialise.assert_not_called()
