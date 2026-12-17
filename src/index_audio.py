"""Index a WAV file you own or have permission to use."""
import argparse
from pathlib import Path
from src.acoustic_features import read_pcm_wav, fingerprint_audio, MAX_REFERENCE_SECONDS
from src.acoustic_index import index_path, register_recording


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--artist", required=True)
    parser.add_argument("--musicbrainz-id", help="Optional recording MBID, not a release ID")
    parser.add_argument("--index", type=Path, default=index_path())
    args = parser.parse_args()
    try:
        audio, rate = read_pcm_wav(args.file, MAX_REFERENCE_SECONDS)
        fingerprints = fingerprint_audio(audio, rate)
        count = register_recording(args.index, args.id, args.title, args.artist,
                                   fingerprints, args.musicbrainz_id)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Unable to index: {exc}\n")
    print(f"Indexed {args.title} — {count} unique fingerprints.")
    print(f"Index: {args.index}")


if __name__ == "__main__":
    main()
