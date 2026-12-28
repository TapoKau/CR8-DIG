"""Build a bounded, original-audio research catalogue, never a commercial library.

The eight fixed references are selected before evaluation. The two deployed
demo recordings keep their original IDs and waveforms. Six new recordings use
three distinct synthesis recipes; all are programmatically composed, not
derived from existing music. The catalogue is optional and the frozen model
is never trained, recalibrated or auto-enabled by this command.
"""
from argparse import ArgumentParser
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve

from src.acoustic_features import SAMPLE_RATE, fingerprint_audio, read_pcm_wav
from src.acoustic_index import register_recording, recognise
from src.demo_index import make_demo, write_demo
from src.ml_catalog import build_catalogue
from src.ml_runtime import load_catalogue
from src.sample_transforms import mix_at_snr, percussion, transform

DEFAULT_DIR = Path(__file__).resolve().parents[1] / ".cr8dig" / "sample-lab"
ARTIST = "CR8 DIG Synth Lab"
LABEL = "CR8 DIG original-signal lab"


@dataclass(frozen=True)
class LabSource:
    id: str
    title: str
    seed: int
    recipe: str

# Reserved fresh seeds; 18 and 89 intentionally retain the deployed fixtures.
SOURCES = (
    LabSource("cr8-demo-amber", "Amber Sequence", 18, "sequence"),
    LabSource("cr8-demo-ruby", "Ruby Sequence", 89, "sequence"),
    LabSource("cr8-lab-jade", "Jade Resonance", 1201, "pluck"),
    LabSource("cr8-lab-onyx", "Onyx Resonance", 1207, "pluck"),
    LabSource("cr8-lab-opal", "Opal Layers", 1213, "chord"),
    LabSource("cr8-lab-pearl", "Pearl Layers", 1217, "chord"),
    LabSource("cr8-lab-topaz", "Topaz Pulse", 1223, "bass"),
    LabSource("cr8-lab-garnet", "Garnet Pulse", 1229, "bass"),
)
UNKNOWN = (
    LabSource("unknown-sequence", "Unindexed Sequence", 1301, "sequence"),
    LabSource("unknown-pluck", "Unindexed Pluck", 1303, "pluck"),
    LabSource("unknown-chord", "Unindexed Chord", 1307, "chord"),
    LabSource("unknown-bass", "Unindexed Bass", 1319, "bass"),
)
QUICK_VARIANTS = ("clean", "speed_up", "slow_down", "chopped", "looped", "layered", "room")
FULL_VARIANTS = QUICK_VARIANTS + ("pitch_up", "pitch_down", "stretch_fast", "stretch_slow")
UNKNOWN_VARIANTS = ("clean", "speed_up", "room")
CLIP_STARTS = (2, 7)
CLIP_SECONDS = 6


def render(source):
    if source.recipe == "sequence":
        return make_demo(source.seed)

    rng = np.random.default_rng(source.seed)
    duration = 18
    audio = np.zeros(duration * SAMPLE_RATE, dtype=np.float32)
    # Independent pitch, onset and envelope distributions. A fixed recipe
    # distinguishes timbres without baking recording labels into the features.
    time = 0.0
    while time < duration - 0.6:
        position = int(time * SAMPLE_RATE)
        length = min(int(rng.uniform(.20, .82) * SAMPLE_RATE), len(audio) - position)
        t = np.arange(length) / SAMPLE_RATE
        midi = int(rng.integers(45, 78))
        frequency = 440 * 2 ** ((midi - 69) / 12)
        if source.recipe == "pluck":
            signal = sum(np.sin(2 * np.pi * frequency * h * t + rng.uniform(0, .3)) / h**1.3
                         for h in (1, 2, 3, 4, 6))
            envelope = np.minimum(t / .008, 1) * np.exp(-t * rng.uniform(6, 13))
        elif source.recipe == "chord":
            intervals = rng.choice([3, 4, 5, 7, 9, 12], 2, replace=False)
            signal = sum(np.sin(2 * np.pi * frequency * 2**(i/12) * t)
                         for i in (0, *intervals)) / 3
            envelope = np.minimum(t / .06, 1) * np.minimum((t[-1] - t) / .05, 1)
        else:
            frequency /= 2
            signal = sum(np.sin(2 * np.pi * frequency * h * t) / h
                         for h in (1, 2, 3, 5, 7))
            envelope = np.minimum(t / .02, 1) * np.exp(-t * rng.uniform(3, 7))
        audio[position:position + length] += (signal * envelope * .22).astype(np.float32)
        time += rng.uniform(.16, .55)
    if source.recipe == "bass":
        audio = mix_at_snr(audio, percussion(len(audio), SAMPLE_RATE, rng), 6)
    return (audio / max(1, np.max(np.abs(audio)) / .95)).astype(np.float32)


def room_effect(clip, seed):
    """A deliberately modest channel simulation, not a real microphone test."""
    ir = np.zeros(int(.13 * SAMPLE_RATE), dtype=np.float32)
    ir[0] = 1
    for seconds, gain in ((.017, .24), (.043, -.15), (.087, .09)):
        ir[int(seconds * SAMPLE_RATE)] = gain
    reverberant = fftconvolve(clip, ir, mode="full")[:len(clip)]
    band = butter(3, (180, 4200), btype="bandpass", fs=SAMPLE_RATE, output="sos")
    filtered = sosfilt(band, reverberant)
    noise = np.random.default_rng(seed).normal(0, 1, len(clip))
    mixed = mix_at_snr(filtered, noise, 12)
    return np.asarray(mixed / max(1, np.max(np.abs(mixed)) / .98), dtype=np.float32)


def make_clip(source, start, variant):
    audio = render(source)[start*SAMPLE_RATE:(start + CLIP_SECONDS)*SAMPLE_RATE]
    seed = source.seed * 100 + start
    return room_effect(audio, seed) if variant == "room" else transform(audio, variant, seed=seed)


def build_catalogue_only(output):
    """Prepare the hosting artifact; generated source WAVs are temporary."""
    with TemporaryDirectory(prefix="cr8-lab-") as temp:
        root = Path(temp)
        manifest = write_references(root)
        return build_catalogue(manifest, output)


def write_references(directory):
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for source in SOURCES:
        filename = source.id + ".wav"
        write_demo(directory / filename, render(source))
        entries.append({"id": source.id, "title": source.title,
                        "artist": ARTIST, "file": filename})
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({"label": LABEL, "references": entries}, indent=2),
                        encoding="utf-8")
    return manifest


def quantized(audio, max_seconds=15):
    stream = BytesIO()
    write_demo(stream, audio)
    return read_pcm_wav(stream.getvalue(), max_seconds)[0]


def source_fingerprints(source):
    # Match the historical seed and quantization of the expanded exact index.
    audio = render(source)
    if source.recipe != "sequence":
        audio = quantized(audio, 30)
    return sorted(set(fingerprint_audio(audio, SAMPLE_RATE)))


def cloud_seed_sql():
    """Offline-generated DML only. Six fixed IDs, one atomic append.

    No conflict handler: any existing ID causes the entire statement to fail.
    An operator verifies the target schema and IDs before applying. No existing
    reference or metadata-cache row can be overwritten by this seed.
    """
    def literal(value):
        return "'" + value.replace("'", "''") + "'"

    recordings, hashes = [], []
    for source in SOURCES[2:]:
        recordings.append(f"({literal(source.id)}, {literal(source.title)}, {literal(ARTIST)}, NULL)")
        for digest, frame in source_fingerprints(source):
            hashes.append(f"({literal(source.id)}, {literal(digest)}, {int(frame)})")
    return (
        "-- Generated original-signal lab seed; run once as administrator.\n"
        "WITH added AS (INSERT INTO cr8dig.recordings (id, title, artist, musicbrainz_id) VALUES\n"
        + ",\n".join(recordings) + "\nRETURNING id),\n"
        "landmarks AS (INSERT INTO cr8dig.fingerprints (recording_id, hash, frame)\n"
        "SELECT f.id, f.hash, f.frame FROM (VALUES\n"
        + ",\n".join(hashes) + "\n) AS f(id, hash, frame) JOIN added ON added.id = f.id\n"
        "RETURNING recording_id)\n"
        "SELECT recording_id, count(*)::int AS fingerprint_count FROM landmarks "
        "GROUP BY recording_id ORDER BY recording_id;\n"
    )


def build_lab(directory):
    """Local, isolated index, model catalogue and ready-to-upload clips."""
    directory = Path(directory)
    manifest = write_references(directory / "references")
    index = directory / "fingerprints.sqlite3"
    for source in SOURCES:
        register_recording(index, source.id, source.title, ARTIST,
                           source_fingerprints(source))
    catalogue = build_catalogue(manifest, directory / "catalogue.json")
    clips = directory / "clips"
    clips.mkdir(exist_ok=True)
    for variant in QUICK_VARIANTS:
        write_demo(clips / f"jade_{variant}.wav", make_clip(SOURCES[2], 2, variant))
    write_demo(clips / "unknown.wav", make_clip(UNKNOWN[1], 2, "clean"))
    return index, catalogue


def outcome(expected, found):
    if found is None:
        return "inconclusive" if expected else "rejected"
    return "correct" if expected == found else "wrong" if expected else "false_accept"


def audit(directory, *, full=False):
    """Compare identical quantized clips with both matchers; never retune."""
    index, catalogue_path = build_lab(directory)
    catalogue = load_catalogue(catalogue_path)
    variants = FULL_VARIANTS if full else QUICK_VARIANTS
    rows = []

    def compare(identifier, variant, expected, audio):
        # Match the browser's PCM quantization rather than evaluating floats;
        # no query file is created or removed.
        signal, rate = quantized(audio), SAMPLE_RATE
        start = perf_counter()
        exact = recognise(index, fingerprint_audio(signal, rate))
        exact_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        learned = catalogue.identify(signal, rate)
        ml_ms = (perf_counter() - start) * 1000
        exact_id = exact["matches"][0]["id"] if exact["status"] == "match" else None
        ml_id = learned["candidate"]["id"] if learned["candidate"] else None
        rows.append({"id": identifier, "variant": variant, "expected": expected,
                     "exact": outcome(expected, exact_id), "ml": outcome(expected, ml_id),
                     "exact_id": exact_id, "ml_id": ml_id,
                     "exact_ms": round(exact_ms, 2), "ml_ms": round(ml_ms, 2)})

    for source in (*SOURCES, *UNKNOWN):
        known = source in SOURCES
        for start in CLIP_STARTS:
            for variant in variants if known else UNKNOWN_VARIANTS:
                compare(f"{source.id}-{start}-{variant}", variant,
                        source.id if known else None, make_clip(source, start, variant))
    compare("silence", "silence", None, np.zeros(CLIP_SECONDS*SAMPLE_RATE, dtype=np.float32))
    compare("noise", "noise", None, np.random.default_rng(1723).normal(0, .03, CLIP_SECONDS*SAMPLE_RATE))
    report = {"model": "cr8-chroma-logistic-v1", "reference_count": len(SOURCES),
              "fresh_sources": 6, "full": full, "rows": rows}
    (directory / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for mode in ("exact", "ml"):
        counts = {key: sum(row[mode] == key for row in rows)
                  for key in ("correct", "wrong", "inconclusive", "rejected", "false_accept")}
        print(mode, counts)
        for variant in variants:
            selected = [r for r in rows if r["variant"] == variant and r["expected"]]
            print(f"  {variant}: {sum(r[mode]=='correct' for r in selected)}/{len(selected)}")
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "catalogue", "audit", "seed-sql"))
    parser.add_argument("--output", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--full", action="store_true", help="Include pitch-only and tempo-only transforms (librosa).")
    args = parser.parse_args()
    if args.action == "build":
        print(build_lab(args.output))
    elif args.action == "catalogue":
        print(build_catalogue_only(args.output / "catalogue.json"))
    elif args.action == "seed-sql":
        args.output.mkdir(parents=True, exist_ok=True)
        path = args.output / "seed_lab.sql"
        path.write_text(cloud_seed_sql(), encoding="utf-8")
        print(path)
    else:
        audit(args.output, full=args.full)


if __name__ == "__main__":
    main()
