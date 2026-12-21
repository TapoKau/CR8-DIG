"""Private command-line administration for the cloud fingerprint database."""
import argparse
import os
from pathlib import Path
import sqlite3

import psycopg
from src import cloud_index
from src.acoustic_features import SAMPLE_RATE, fingerprint_audio
from src.acoustic_index import SCHEMA_VERSION, IndexVersionError, index_path
from src.demo_index import make_demo
from src.deployment import validate_database_url


def migrate_local(url, source):
    if not source.is_file():
        raise ValueError("SQLite source does not exist.")
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("SQLite source version is incompatible.")
        for row in db.execute("SELECT * FROM recordings"):
            fingerprints = db.execute(
                "SELECT hash, frame FROM fingerprints WHERE recording_id=?",
                (row["id"],),
            ).fetchall()
            cloud_index.register_recording(url, row["id"], row["title"], row["artist"],
                                           [tuple(fp) for fp in fingerprints],
                                           row["musicbrainz_id"])


def seed_demo(url):
    """Index only the two original, procedurally generated demo recordings."""
    for seed, id_, title in [(18, "cr8-demo-amber", "Amber Sequence"),
                              (89, "cr8-demo-ruby", "Ruby Sequence")]:
        cloud_index.register_recording(url, id_, title, "CR8 DIG Synth Lab",
                                       fingerprint_audio(make_demo(seed), SAMPLE_RATE))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "seed-demo", "migrate-local"))
    parser.add_argument("--source", type=Path, default=index_path())
    args = parser.parse_args()
    try:
        # Separate credential: the API runtime must never receive this DSN.
        url = os.environ.get("CR8_DIG_ADMIN_DATABASE_URL")
        if not url:
            raise ValueError("Set CR8_DIG_ADMIN_DATABASE_URL in a private admin shell.")
        validate_database_url(url)
        if args.command == "init":
            cloud_index.initialise(url)
        elif args.command == "seed-demo":
            seed_demo(url)
        else:
            migrate_local(url, args.source)
        print(f"Cloud index: {cloud_index.count_recordings(url, admin=True)} recordings.")
    except (psycopg.Error, sqlite3.Error, IndexVersionError, OSError):
        parser.exit(1, "Database unavailable or incompatible. Check configuration and migration.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
