"""Generate a reproducible, labelled, synthetic audio-recognition dataset."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import librosa
import numpy as np
import scipy

from src.acoustic_features import SAMPLE_RATE
from src.demo_index import make_demo, write_demo
from src.sample_transforms import TRANSFORMS, transform

DEFAULT_DATASET = Path(__file__).resolve().parents[1] / ".cr8dig" / "sample-eval"
SCHEMA_VERSION = 1
SOURCE_SECONDS = 18
CLIP_SECONDS = 6
CLIP_STARTS = (3, 10)
# Split original recordings, not transformed queries, to prevent leakage.
SOURCES = {
    "development": {"reference": [101, 103, 107, 109], "unknown": [127, 131]},
    "evaluation": {"reference": [211, 223, 227, 229], "unknown": [233, 239]},
}
NEGATIVE_TRANSFORMS = ("clean", "speed_up", "pitch_up")


def digest(path):
    with Path(path).open("rb") as file:
        return sha256(file.read()).hexdigest()


def save_wav(root, relative_path, audio):
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    write_demo(path, audio)
    return {
        "path": relative_path,
        "sha256": digest(path),
        "duration_seconds": round(len(audio) / SAMPLE_RATE, 6),
    }


def build_dataset(output, *, variants=None, sources=None, control_seeds=None):
    """Create WAVs plus their answers. Optional variant subset is for unit tests."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    variants = tuple(TRANSFORMS) if variants is None else tuple(variants)
    if not variants or len(variants) != len(set(variants)) or not set(variants) <= set(TRANSFORMS):
        raise ValueError("Variants must be unique known transformations.")
    # Explicit seed partitions let a later experiment reserve fresh sources.
    # The original benchmark's default data and seed ordering remain unchanged.
    sources = SOURCES if sources is None else sources
    if not sources or not set(sources) <= set(SOURCES):
        raise ValueError("Invalid source split.")
    seeds = []
    for groups in sources.values():
        if set(groups) != {"reference", "unknown"} or not all(groups.values()):
            raise ValueError("Every split needs reference and unknown sources.")
        seeds.extend(groups["reference"] + groups["unknown"])
    if len(seeds) != len(set(seeds)):
        raise ValueError("Source seeds must be disjoint.")
    control_seeds = {"development": 997, "evaluation": 991} if control_seeds is None else control_seeds
    if any(split not in control_seeds for split in sources):
        raise ValueError("Each split needs a white-noise control seed.")
    if set(control_seeds.values()) & set(seeds):
        raise ValueError("Noise control must use a separate seed.")
    references, queries = [], []
    for split, groups in sources.items():
        for category, seeds in groups.items():
            for number, seed in enumerate(seeds, 1):
                source_id = f"{split}-{category}-{number:02d}"
                audio = make_demo(seed, duration=SOURCE_SECONDS)
                expected = source_id if category == "reference" else None
                if expected:
                    references.append({
                        "id": source_id, "split": split, "source_seed": seed,
                        **save_wav(output, f"references/{source_id}.wav", audio),
                    })
                names = variants if expected else tuple(
                    variant for variant in NEGATIVE_TRANSFORMS if variant in variants
                )
                for start in CLIP_STARTS:
                    clip = audio[start * SAMPLE_RATE:(start + CLIP_SECONDS) * SAMPLE_RATE]
                    for name in names:
                        # Record the exact RNG seed for stochastic transforms.
                        transform_seed = seed * 1000 + start * 20 + tuple(TRANSFORMS).index(name)
                        transformed = transform(clip, name, seed=transform_seed)
                        identifier = f"{source_id}-{start:02d}s-{name}"
                        queries.append({
                            "id": identifier, "source_id": source_id, "source_seed": seed,
                            "split": split, "expected_recording_id": expected,
                            "transform": name, "parameters": TRANSFORMS[name],
                            "transform_seed": transform_seed, "start_seconds": start,
                            **save_wav(output, f"queries/{identifier}.wav", transformed),
                        })
        # Always include pure noise and silence as out-of-library controls.
        for control, seed in [("silence", None), ("white_noise", control_seeds[split])]:
            samples = CLIP_SECONDS * SAMPLE_RATE
            audio = (np.zeros(samples, dtype=np.float32) if seed is None else
                     np.random.default_rng(seed).normal(0, .03, samples).astype(np.float32))
            identifier = f"{split}-{control}"
            queries.append({
                "id": identifier, "source_id": identifier, "source_seed": seed,
                "split": split, "expected_recording_id": None, "transform": control,
                "parameters": {"noise_std": .03} if seed is not None else {},
                "transform_seed": seed, "start_seconds": None,
                **save_wav(output, f"queries/{identifier}.wav", audio),
            })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "description": "Original procedurally generated signals; no commercial audio.",
        "sample_rate": SAMPLE_RATE,
        "clip_seconds": CLIP_SECONDS,
        "clip_starts": list(CLIP_STARTS),
        "source_seconds": SOURCE_SECONDS,
        "transforms": {name: TRANSFORMS[name] for name in variants},
        "versions": {"numpy": np.__version__, "scipy": scipy.__version__, "librosa": librosa.__version__},
        "references": references,
        "queries": queries,
    }
    # Publish the manifest only when all recordings and clips were generated.
    temporary = output / "manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.replace(output / "manifest.json")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    manifest = build_dataset(args.output)
    print(f"Reference recordings: {len(manifest['references'])}")
    for split in SOURCES:
        queries = [query for query in manifest["queries"] if query["split"] == split]
        positives = sum(query["expected_recording_id"] is not None for query in queries)
        print(f"{split}: {positives} known excerpts + {len(queries) - positives} unknowns")
    print(f"Dataset manifest: {args.output / 'manifest.json'}")


if __name__ == "__main__":
    main()
