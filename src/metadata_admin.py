"""Warm the optional cache from an operator's network, without downloading music.

With no --apply, only retrieve and validate public recording metadata.
With --apply, use the same narrow runtime write capability as the API.
The host owner must approve provisioning and any writes first.
"""
import argparse
import os
from uuid import UUID

import requests
from src import metadata_cache
from src.deployment import settings_from_env
from src.services.musicbrainz_service import get_sample_relationships


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording_id", type=UUID)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        recording_id = str(args.recording_id)
        data = get_sample_relationships(recording_id)
        clean = metadata_cache.snapshot(recording_id, data)
        print("MusicBrainz recording:", clean["recording"]["title"], "—", clean["recording"]["artist"])
        print("Sources:", len(clean["samples_from"]), "Later uses:", len(clean["sampled_by"]))
        if not args.apply:
            print("Read-only preview. No cache data written.")
            return
        # Never use an administrator DSN or load an env file implicitly.
        settings = settings_from_env(os.environ)
        if not settings.cloud or not settings.metadata_cache:
            raise ValueError("Enable the cloud metadata cache in a private runtime shell.")
        if not metadata_cache.store(settings, recording_id, data):
            raise ValueError("Invalid or oversized metadata snapshot.")
        print("Stored validated metadata snapshot.")
    except (requests.RequestException, metadata_cache.CacheUnavailable, ValueError, KeyError, TypeError):
        parser.exit(1, "Metadata unavailable or cache not configured. No successful write confirmed.\n")


if __name__ == "__main__":
    main()
