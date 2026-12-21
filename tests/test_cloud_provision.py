"""Validate setup inputs without contacting a real Supabase database."""
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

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


def test_pooler_uri_encodes_credentials_and_certificate_path():
    url = pooler_url("aws-0-eu-west-1.pooler.supabase.com", "abcdef1234567890abcd",
                     "postgres", "secret@with:/# chars", "C:/My Certificates/root.crt")
    parsed = urlsplit(url)
    assert unquote(parsed.password) == "secret@with:/# chars"
    assert parsed.username == "postgres.abcdef1234567890abcd"
    assert parsed.port == 5432
    assert parse_qs(parsed.query) == {"sslmode": ["verify-full"], "sslrootcert": ["C:/My Certificates/root.crt"]}


def test_runtime_uri_uses_custom_pooler_identity():
    p = urlsplit(pooler_url("aws-0-eu-west-1.pooler.supabase.com", "abcdef1234567890abcd",
                           "cr8dig_runtime", "A" * 32, "/etc/secrets/supabase-ca.crt"))
    assert p.username == "cr8dig_runtime.abcdef1234567890abcd"
