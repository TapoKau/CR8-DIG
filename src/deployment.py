"""Runtime configuration: local SQLite or explicitly enabled cloud mode."""
from dataclasses import dataclass
import os
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Settings:
    cloud: bool
    database_url: str | None
    origins: tuple[str, ...]
    recognition_limit: int
    metadata_limit: int


def origin(value, cloud):
    parsed = urlsplit(value)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or "*" in value or (cloud and parsed.scheme != "https")):
        raise ValueError("Configure exact origins (HTTPS in cloud mode), without a path or wildcard.")
    return f"{parsed.scheme}://{parsed.netloc}"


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
        parsed = urlsplit(database_url)
        if (parsed.scheme not in ("postgresql", "postgres") or not parsed.hostname
                or parse_qs(parsed.query).get("sslmode", [""])[0] not in ("require", "verify-ca", "verify-full")):
            raise ValueError("Cloud mode requires a PostgreSQL URL with encrypted SSL connections.")
    elif database_url:
        # Local experiments must not accidentally write or query a live cloud index.
        raise ValueError("Set CR8_DIG_MODE=cloud explicitly to use PostgreSQL.")
    value = env.get("CR8_DIG_ALLOWED_ORIGINS", "")
    if not value and cloud:
        raise ValueError("Cloud mode requires an explicit CR8_DIG_ALLOWED_ORIGINS list.")
    defaults = ("http://localhost:5173", "http://127.0.0.1:5173")
    entries = tuple(origin(part.strip(), cloud) for part in value.split(",") if part.strip())
    if cloud and not entries:
        raise ValueError("Provide at least one HTTPS origin.")
    allowed = entries if cloud else tuple(dict.fromkeys((*defaults, *entries)))
    def limit(name, default):
        try:
            value = int(env.get(name, default))
        except (ValueError, TypeError):
            raise ValueError(f"{name} must be a positive integer.") from None
        if not 1 <= value <= 300:
            raise ValueError(f"{name} must be between 1 and 300.")
        return value
    return Settings(cloud, database_url, allowed,
                    limit("CR8_DIG_RECOGNITION_PER_MINUTE", 12),
                    limit("CR8_DIG_METADATA_PER_MINUTE", 45))
