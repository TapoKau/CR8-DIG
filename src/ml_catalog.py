"""Private offline catalogue builder; only use original or authorized audio."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.acoustic_features import read_pcm_wav, fingerprint_audio, SAMPLE_RATE
from src.acoustic_index import register_recording
from src.demo_index import make_demo, write_demo
from src.ml_features import chroma
from src.ml_runtime import (MODEL_ID, MAX_REFERENCE_SECONDS, MAX_REFERENCES,
                            MIN_REFERENCES, MAX_CATALOG_BYTES, load_catalogue,
                            metadata, label, read_json)
from src.sample_transforms import speed_change

DEFAULT_DIR = Path(__file__).resolve().parents[1] / ".cr8dig" / "ml-demo"


def build_catalogue(manifest_path, output):
    """Encode approved WAV excerpts offline, with no remote URLs or uploads."""
    manifest_path = Path(manifest_path).resolve()
    root = manifest_path.parent
    manifest = read_json(manifest_path, 64 * 1024)
    entries = manifest["references"]
    if not isinstance(entries, list) or not MIN_REFERENCES <= len(entries) <= MAX_REFERENCES:
        raise ValueError("Experimental catalogue must contain 2–8 references.")
    result = {"schema_version": 1, "model_id": MODEL_ID,
              "label": label(manifest["label"]), "references": []}
    for entry in entries:
        id_, title, artist, mbid = metadata(entry)
        path = (root / entry["file"]).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() != ".wav":
            raise ValueError("Use WAV files inside the manifest directory.")
        # Bound the entire source file, not only the WAV data chunk; an odd
        # container can have extra trailing bytes outside the declared audio.
        if path.stat().st_size > 12 * 1024 * 1024:
            raise ValueError("Reference WAV exceeds 12 MB.")
        audio, rate = read_pcm_wav(path, MAX_REFERENCE_SECONDS)
        result["references"].append({
            "id": id_, "title": title, "artist": artist, "musicbrainz_id": mbid,
            # Hash records provenance; it is not proof of copyright permission.
            "source_sha256": sha256(path.read_bytes()).hexdigest(),
            "chroma": chroma(audio, rate).tolist(),
        })
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Validate before atomically replacing an existing catalogue. A failed build
    # leaves the existing artifact intact; API loads only on restart.
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                dir=output.parent, suffix=".json") as stream:
            temporary = Path(stream.name)
            json.dump(result, stream, allow_nan=False, separators=(",", ":"))
        if temporary.stat().st_size > MAX_CATALOG_BYTES:
            raise ValueError("Catalogue artifact exceeds the size limit.")
        load_catalogue(temporary)
        temporary.replace(output)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return output


def demo(directory=DEFAULT_DIR):
    """Use the published synthetic holdout sources for a reproducible demo.

    These are not new test data; the previously reported holdout was already
    inspected. Demo generation does not retrain or adjust thresholds.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for seed, title in zip((307, 311, 313, 317),
                           ("Copper Groove", "Saffron Groove", "Cedar Groove", "Indigo Groove")):
        filename = f"{seed}.wav"
        write_demo(directory / filename, make_demo(seed, duration=18))
        id_ = f"ml-demo-{seed}"
        entries.append({"id": id_, "title": title,
                        "artist": "CR8 DIG Synth Lab", "file": filename})
        # Separate exact index, built from the same quantized WAVs as the ML
        # catalogue. Do not alter the user's normal CR8 DIG reference index.
        audio, rate = read_pcm_wav(directory / filename, MAX_REFERENCE_SECONDS)
        register_recording(directory / "fingerprints.sqlite3", id_, title,
                           "CR8 DIG Synth Lab", fingerprint_audio(audio, rate))
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({"label": "CR8 DIG synthetic sample lab",
                                    "references": entries}, indent=2), encoding="utf-8")
    clip = make_demo(307, duration=18)[3*SAMPLE_RATE:9*SAMPLE_RATE]
    write_demo(directory / "copper_clean.wav", clip)
    write_demo(directory / "copper_sped_up.wav", speed_change(clip, 1.15))
    write_demo(directory / "outside_catalogue.wav", make_demo(331, duration=6))
    return build_catalogue(manifest, directory / "catalogue.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    example = commands.add_parser("demo")
    example.add_argument("--output", type=Path, default=DEFAULT_DIR)
    build = commands.add_parser("build")
    build.add_argument("manifest", type=Path)
    build.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        path = demo(args.output) if args.command == "demo" else build_catalogue(args.manifest, args.output)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"Catalogue build failed: {exc}\n")
    print(f"Catalogue: {path}")
    print("Set CR8_DIG_ML_CATALOG to this file and restart the API to opt into experimental recognition.")


if __name__ == "__main__":
    main()
