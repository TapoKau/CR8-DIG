"""Switch reference storage without changing the recognition algorithm."""
import sqlite3
from src.acoustic_index import index_path, count_recordings, recognise, IndexVersionError


class StoreUnavailable(RuntimeError):
    pass


def _cloud_call(function, *args):
    import psycopg
    from src import cloud_index
    try:
        return getattr(cloud_index, function)(*args)
    except (psycopg.Error, IndexVersionError, OSError):
        raise StoreUnavailable("The reference index is unavailable.") from None


def count(settings):
    if settings.cloud:
        return _cloud_call("count_recordings", settings.database_url)
    try:
        return count_recordings(index_path())
    except (sqlite3.Error, ValueError, OSError):
        raise StoreUnavailable("The reference index is unavailable.") from None


def match(settings, fingerprints):
    if settings.cloud:
        return _cloud_call("recognise", settings.database_url, fingerprints)
    try:
        return recognise(index_path(), fingerprints)
    except (sqlite3.Error, IndexVersionError, OSError):
        raise StoreUnavailable("The reference index is unavailable.") from None


def budget(settings, scope, limit):
    if not settings.cloud:
        return True
    return _cloud_call("take_budget", settings.database_url, scope, limit)
