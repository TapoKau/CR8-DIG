"""Evaluate the existing fingerprint matcher on held-out labelled excerpts."""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from time import perf_counter

from src.acoustic_features import (
    fingerprint_audio, read_pcm_wav, MAX_REFERENCE_SECONDS, SAMPLE_RATE,
    N_FFT, HOP_LENGTH,
)
from src.acoustic_index import (
    recognise, register_recording, MIN_VOTES, MIN_DISTINCT_HASHES,
    MIN_QUERY_COVERAGE, AMBIGUITY_RATIO,
)
from src.sample_dataset import DEFAULT_DATASET, SCHEMA_VERSION, digest

SPLITS = ("development", "evaluation")
BASELINE_SETTINGS = {
    "sample_rate": SAMPLE_RATE,
    "fft_size": N_FFT,
    "hop_length": HOP_LENGTH,
    "min_votes": MIN_VOTES,
    "min_distinct_hashes": MIN_DISTINCT_HASHES,
    "min_query_coverage": MIN_QUERY_COVERAGE,
    "ambiguity_ratio": AMBIGUITY_RATIO,
}


def validate_manifest(manifest, required_splits=SPLITS):
    """Reject duplicate IDs, split leakage and invalid reference labels."""
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported dataset manifest version.")
    if manifest.get("sample_rate") != SAMPLE_RATE:
        raise ValueError("Dataset sample rate does not match the baseline.")
    references, queries = manifest["references"], manifest["queries"]
    if not references or not queries:
        raise ValueError("A benchmark requires references and queries.")
    ids, paths, source_splits, seed_splits, reference_by_id = set(), set(), {}, {}, {}

    def register_entry(entry, source_id):
        split, identifier, path = entry["split"], entry["id"], entry["path"]
        if split not in SPLITS or identifier in ids or path in paths:
            raise ValueError("Invalid split or duplicate entry ID/path.")
        ids.add(identifier)
        paths.add(path)
        if source_splits.setdefault(source_id, split) != split:
            raise ValueError("Source recording appears in both splits.")
        seed = entry.get("source_seed")
        if seed is not None and seed_splits.setdefault(seed, split) != split:
            raise ValueError("Source seed appears in both splits.")

    reference_seeds = set()
    for ref in references:
        register_entry(ref, ref["id"])
        if ref["source_seed"] in reference_seeds:
            raise ValueError("Duplicate reference source seed.")
        reference_seeds.add(ref["source_seed"])
        reference_by_id[ref["id"]] = ref
    for query in queries:
        register_entry(query, query["source_id"])
        expected = query["expected_recording_id"]
        if expected is None:
            if query["source_id"] in reference_by_id or query["source_seed"] in reference_seeds:
                raise ValueError("Unknown query uses an indexed source.")
        elif (expected not in reference_by_id or expected != query["source_id"]
              or reference_by_id[expected]["split"] != query["split"]
              or reference_by_id[expected]["source_seed"] != query["source_seed"]):
            raise ValueError("Query has an invalid or cross-split reference label.")
    for split in required_splits:
        if not any(ref["split"] == split for ref in references):
            raise ValueError(f"No references for {split}.")
        if not any(query["split"] == split for query in queries):
            raise ValueError(f"No queries for {split}.")


def checked_path(root, entry):
    """Verify that benchmark inputs match the generated manifest."""
    root = Path(root).resolve()
    path = (root / entry["path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing or out-of-dataset audio: {entry['id']}")
    if digest(path) != entry["sha256"]:
        raise ValueError(f"Audio checksum mismatch: {entry['id']}")
    return path


def classify(query, result):
    expected = query["expected_recording_id"]
    matches = result["matches"]
    confirmed = matches[0] if result["status"] == "match" and matches else None
    prediction = confirmed["id"] if confirmed else None
    if confirmed:
        outcome = ("correct_match" if prediction == expected else
                   "false_accept" if expected is None else "wrong_match")
    elif result["status"] == "no_match":
        outcome = "correct_rejection" if expected is None else "missed_match"
    else:
        outcome = "inconclusive"
    top = matches[0] if matches else {}
    return {
        "query_id": query["id"],
        "split": query["split"],
        "source_id": query["source_id"],
        "transform": query["transform"],
        "expected_id": expected,
        "predicted_id": prediction,
        "status": result["status"],
        "outcome": outcome,
        "candidate_ids": [match["id"] for match in matches[:3]],
        "matching_fingerprints": top.get("matching_fingerprints", 0),
        "query_coverage": top.get("query_coverage", 0),
        "offset_seconds": top.get("offset_seconds"),
        "query_fingerprints": result["query_fingerprints"],
    }


def evaluate(dataset, splits=SPLITS):
    dataset = Path(dataset)
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    selected = tuple(splits)
    if not selected or len(selected) != len(set(selected)) or not set(selected) <= set(SPLITS):
        raise ValueError("Choose development, evaluation or both.")
    validate_manifest(manifest, required_splits=selected)
    rows = []
    for split in selected:
        # Use a fresh, isolated index for each split. Never touch the app's
        # .cr8dig/fingerprints.sqlite3 or add transformed queries to a reference.
        with TemporaryDirectory(prefix="cr8-baseline-") as temporary:
            index = Path(temporary) / "benchmark.sqlite3"
            references = [ref for ref in manifest["references"] if ref["split"] == split]
            for ref in references:
                path = checked_path(dataset, ref)
                audio, rate = read_pcm_wav(path, MAX_REFERENCE_SECONDS)
                register_recording(index, ref["id"], ref["id"], "Synth Lab",
                                   fingerprint_audio(audio, rate))
            for query in manifest["queries"]:
                if query["split"] != split:
                    continue
                path = checked_path(dataset, query)
                audio, rate = read_pcm_wav(path)
                start = perf_counter()
                result = recognise(index, fingerprint_audio(audio, rate))
                row = classify(query, result)
                row["processing_ms"] = round((perf_counter() - start) * 1000, 2)
                rows.append(row)
    return manifest, rows


def rate(numerator, denominator):
    return numerator / denominator if denominator else None


def summarise(rows):
    known = [row for row in rows if row["expected_id"] is not None]
    unknown = [row for row in rows if row["expected_id"] is None]
    outcomes = Counter(row["outcome"] for row in rows)
    return {
        "known": len(known),
        "unknown": len(unknown),
        "correct_matches": outcomes["correct_match"],
        "missed_matches": outcomes["missed_match"],
        "wrong_matches": outcomes["wrong_match"],
        "known_inconclusive": sum(row["outcome"] == "inconclusive" for row in known),
        "false_accepts": outcomes["false_accept"],
        "correct_rejections": outcomes["correct_rejection"],
        "unknown_inconclusive": sum(row["outcome"] == "inconclusive" for row in unknown),
        "top1_accuracy": rate(outcomes["correct_match"], len(known)),
        "false_accept_rate": rate(outcomes["false_accept"], len(unknown)),
        "candidate_recall_at_3": rate(
            sum(row["expected_id"] in row["candidate_ids"] for row in known), len(known)),
    }


def make_summary(manifest, rows):
    return {
        "method": "Existing peak-pair acoustic fingerprints + SQLite offset voting",
        "settings": BASELINE_SETTINGS,
        "dataset_versions": manifest["versions"],
        "clip_seconds": manifest["clip_seconds"],
        "clip_starts": manifest["clip_starts"],
        "transform_parameters": manifest["transforms"],
        "python": platform.python_version(),
        "splits": {
            split: {
                "references": sum(ref["split"] == split for ref in manifest["references"]),
                "overall": summarise([row for row in rows if row["split"] == split]),
                "by_transform": {
                    name: summarise([row for row in rows if row["split"] == split
                                     and row["transform"] == name and row["expected_id"] is not None])
                    for name in manifest["transforms"]
                },
            }
            for split in SPLITS if any(row["split"] == split for row in rows)
        },
    }


def percentage(value):
    return "n/a" if value is None else f"{100 * value:.1f}%"


def render_report(summary, manifest_hash):
    lines = [
        "# CR8 DIG — Transformed sample baseline",
        "",
        "Reproducible synthetic benchmark of the original acoustic matcher, **not a trained ML model**.",
        "Source recordings are separated into development and evaluation sets; each split has its own",
        "reference index. All transformed clips are queries only. No commercial recordings are included.",
        "",
        f"Manifest SHA-256: `{manifest_hash}`",
        "",
        f"Python {summary['python']}; " + ", ".join(
            f"{name} {value}" for name, value in summary["dataset_versions"].items()) + ".",
        "",
        "## Experiment configuration",
        "",
        f"Each reference contributes {len(summary['clip_starts'])} nominal "
        f"{summary['clip_seconds']}-second excerpts beginning at {summary['clip_starts']} seconds.",
        "Transformations are tested individually, rather than in combinations.",
        "",
        "| Transformation | Parameters |",
        "|---|---|",
        *[f"| {name} | " + (", ".join(f"{key}={value}" for key, value in params.items()) or "none") + " |"
          for name, params in summary["transform_parameters"].items()],
        "",
        "Unchanged matcher settings: " + ", ".join(
            f"{name}={value}" for name, value in summary["settings"].items()) + ".",
        "",
        "## Overall results",
        "",
        "| Split | References | Known clips | Correct top-1 | Wrong matches | Missed | Inconclusive (known) | Unknown clips | False accepts | Correct rejections | Inconclusive (unknown) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for split, result in summary["splits"].items():
        overall = result["overall"]
        lines.append(
            f"| {split} | {result['references']} | {overall['known']} | "
            f"{overall['correct_matches']} ({percentage(overall['top1_accuracy'])}) | "
            f"{overall['wrong_matches']} | {overall['missed_matches']} | {overall['known_inconclusive']} | "
            f"{overall['unknown']} | {overall['false_accepts']} ({percentage(overall['false_accept_rate'])}) | "
            f"{overall['correct_rejections']} | {overall['unknown_inconclusive']} |"
        )
    for split, result in summary["splits"].items():
        lines.extend(["", f"## {split.title()} — known excerpts by transformation", "",
                      "| Transformation | Correct / total | Top-1 | Wrong | Missed | Inconclusive |",
                      "|---|---:|---:|---:|---:|---:|"])
        for name, counts in result["by_transform"].items():
            lines.append(
                f"| {name} | {counts['correct_matches']} / {counts['known']} | "
                f"{percentage(counts['top1_accuracy'])} | {counts['wrong_matches']} | "
                f"{counts['missed_matches']} | {counts['known_inconclusive']} |"
            )
    lines.extend([
        "", "## Interpretation and limits", "",
        "- Top-1 = confirmed correct recording IDs / known queries. Non-confirmed results are misses",
        "  or inconclusive; a candidate in an ambiguous list is not counted as correct.",
        "- False acceptance = confirmed recording matches / out-of-library queries. Unknown clips",
        "  include unrelated transformed recordings, noise and silence.",
        "- A zero false-accept count on this small set does not establish a universal false-positive rate.",
        "- The independent pitch and time transformations use Librosa; playback-speed changes use",
        "  resampling and therefore alter both pitch and tempo.",
        "- Thresholds are unchanged from the prior recognition milestone. This report is a baseline,",
        "  not an accuracy claim for commercial music, real production effects, or microphone acoustics.",
        "- All references share a single procedural synthesis recipe, and only four references are",
        "  indexed per split. The benchmark does not test different artists, genres or large-catalog scale.",
        "- Use development recordings to choose/tune a future model. Do not tune to these evaluation",
        "  results; reserve a fresh source-disjoint final test set before claiming model generalisation.",
        "- A source recording is present in its own split's reference index at inference, but it is",
        "  absent from the other split. This reflects a retrieval task rather than classification of",
        "  unseen labels without a reference library.",
        "", "## Reproduce", "",
        "```powershell",
        ".\\.venv\\Scripts\\python.exe -m src.sample_dataset",
        ".\\.venv\\Scripts\\python.exe -m src.evaluate_samples",
        "```",
        "",
        "The generated `baseline/results.csv` includes the expected ID, confirmed prediction,",
        "status, top candidates, fingerprint evidence and processing time for every query.",
        "Exact results can vary with dependency versions; repeat comparisons with the same manifest.",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--split", choices=(*SPLITS, "both"), default="both")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or args.dataset / "baseline"
    try:
        manifest, rows = evaluate(args.dataset, SPLITS if args.split == "both" else (args.split,))
        summary = make_summary(manifest, rows)
        output.mkdir(parents=True, exist_ok=True)
        (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        with (output / "results.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({**row, "candidate_ids": json.dumps(row["candidate_ids"])} for row in rows)
        report = render_report(summary, digest(args.dataset / "manifest.json"))
        (output / "report.md").write_text(report, encoding="utf-8")
        print(report)
        print("Results:", output)
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"Benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
