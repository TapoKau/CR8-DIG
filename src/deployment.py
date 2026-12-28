"""Validate deployment settings at startup; never include secrets in repr/logging."""
from dataclasses import dataclass, field
import os
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Settings:
    cloud: bool
    database_url: str | None = field(repr=False)
    origins: tuple[str, ...]
    recognition_limit: int
    metadata_limit: int
    metadata_cache: bool = False


def origin(value, cloud):
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError("Configure exact origins (HTTPS in cloud mode).") from None
    if (parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or "*" in value or any(ch.isspace() for ch in value)
            or (cloud and parsed.scheme != "https") or port == 0):
        raise ValueError("Configure exact origins (HTTPS in cloud mode), without a path or wildcard.")
    # Browsers omit default ports in Origin. Canonicalize to match their header.
    host = parsed.hostname.lower()
    host = f"[{host}]" if ":" in host else host
    suffix = f":{port}" if port and port != (443 if parsed.scheme == "https" else 80) else ""
    return f"{parsed.scheme}://{host}{suffix}"


def validate_database_url(url):
    """Require authenticated TLS, not just encrypted transport; hide the DSN on error."""
    try:
        parsed = urlsplit(url)
        parameters = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        valid = (parsed.scheme in ("postgresql", "postgres") and parsed.hostname
                 and parsed.username and parsed.password and parsed.path not in ("", "/")
                 and parsed.port != 0 and not parsed.fragment and "," not in parsed.netloc
                 and parameters.get("sslmode") == ["verify-full"]
                 and len(parameters.get("sslrootcert", [])) == 1
                 and bool(parameters["sslrootcert"][0])
                 # Avoid URL query parameters overriding the audited host/user/TLS settings.
                 and set(parameters) <= {"sslmode", "sslrootcert"})
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise ValueError("Use a PostgreSQL URI with sslmode=verify-full and sslrootcert, "
                         "including dedicated credentials and database name.")
    return url


def settings_from_env(env=None):
    env = os.environ if env is None else env
    mode = env.get("CR8_DIG_MODE", "local")
    if mode not in ("local", "cloud"):
        raise ValueError("CR8_DIG_MODE must be local or cloud.")
    cloud = mode == "cloud"
    database_url = env.get("CR8_DIG_DATABASE_URL") or None
    if cloud:
        if not database_url:
            raise ValueError("Cloud mode requires CR8_DIG_DATABASE_URL.")
        validate_database_url(database_url)
        # The administrative credential should never coexist in the web service.
        if env.get("CR8_DIG_ADMIN_DATABASE_URL"):
            raise ValueError("Administrative database credentials must not be in the web runtime.")
    elif database_url:
        raise ValueError("Set CR8_DIG_MODE=cloud explicitly to use PostgreSQL.")

    value = env.get("CR8_DIG_ALLOWED_ORIGINS", "")
    if not value and cloud:
        raise ValueError("Cloud mode requires an explicit CR8_DIG_ALLOWED_ORIGINS list.")
    defaults = ("http://localhost:5173", "http://127.0.0.1:5173")
    entries = tuple(origin(part.strip(), cloud) for part in value.split(",") if part.strip())
    if cloud and not entries:
        raise ValueError("Provide at least one HTTPS origin.")
    allowed = tuple(dict.fromkeys(entries if cloud else (*defaults, *entries)))

    def limit(name, default):
        try:
            value = int(env.get(name, default))
        except (ValueError, TypeError):
            raise ValueError(f"{name} must be a positive integer.") from None
        if not 1 <= value <= 300:
            raise ValueError(f"{name} must be between 1 and 300.")
        return value

    cache = env.get("CR8_DIG_METADATA_CACHE", "0")
    if cache not in ("0", "1") or (cache == "1" and not cloud):
        raise ValueError("CR8_DIG_METADATA_CACHE must be 0 or 1; enable only in cloud mode.")

    return Settings(cloud, database_url, allowed,
                    limit("CR8_DIG_RECOGNITION_PER_MINUTE", 12),
                    limit("CR8_DIG_METADATA_PER_MINUTE", 45), cache == "1")
