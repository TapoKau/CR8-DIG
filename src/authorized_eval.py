"""Private, offline evaluation of authorized reference and query recordings.

This command never contacts a music service, changes a hosted index, reads
cloud credentials, or trains a model. Expected IDs are used only to score
already-computed predictions. The temporary index is isolated from production.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from src.acoustic_features import MAX_QUERY_BYTES, read_pcm_wav, fingerprint_audio
from src.acoustic_index import recognise
from src.metric_runtime import (MODEL_PATH, MAX_MODEL_BYTES, MAX_REFERENCE_SECONDS,
                                load_catalogue, load_model)
from src.reference_import import (MAX_BATCH, ID_PATTERN, RIGHTS, identity,
                                  prepare, reviewed_batch, append_local)

MAX_MANIFEST_BYTES = 128 * 1024
MAX_QUERIES = 128
MAX_EXPECTED = 5
CONDITIONS = ("clean", "microphone", "pitch", "tempo", "chopped", "looped",
              "layered", "multi_source", "unrelated", "silence", "other")
METHODS = ("exact", "metric")
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / ".cr8dig" / "authorized-eval.json"


def safe_id(value):
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError("Use a short, anonymous alphanumeric ID.")
    return value


def local_wav(directory, filename):
    """Accept only regular WAV files within the private manifest directory."""
    if not isinstance(filename, str) or not filename:
        raise ValueError("Use a relative WAV file path.")
    relative = Path(filename)
    path = (directory / relative).resolve()
    if (relative.is_absolute() or not path.is_relative_to(directory)
            or not path.is_file() or path.suffix.lower() != ".wav"):
        raise ValueError("Query WAV must remain inside the manifest directory.")
    return path


def query_permission(query):
    rights = query.get("rights")
    if (not isinstance(rights, dict) or rights.get("basis") not in RIGHTS
            or rights.get("evaluation_authorized") is not True):
        raise ValueError("Each query requires explicit private evaluation permission.")
    note = rights.get("evidence")
    if (not isinstance(note, str) or not 1 <= len(note.strip()) <= 1000
            or any(ord(c) < 32 for c in note)):
        raise ValueError("Record a short private provenance note for each query.")


def validate_manifest(data):
    """Validate labels/permissions separately from matching; no model access."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Use authorized evaluation manifest version 1.")
    if data.get("dataset_kind") not in ("authorized_recordings", "synthetic_fixture", "mixed"):
        raise ValueError("Identify whether the evaluation is real, synthetic or mixed.")
    references, queries = data.get("references"), data.get("queries")
    if not isinstance(references, list) or not 2 <= len(references) <= MAX_BATCH:
        raise ValueError("Provide 2–32 indexed recordings.")
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        raise ValueError("Provide 1–128 query clips.")
    ids = set()
    for reference in references:
        if not isinstance(reference, dict):
            raise ValueError("Expected reference object.")
        id_, *_ = identity(reference)
        if id_ in ids:
            raise ValueError("Duplicate reference ID.")
        ids.add(id_)
    query_ids, groups = set(), {}
    for row in queries:
        if not isinstance(row, dict):
            raise ValueError("Expected query object.")
        id_, group = safe_id(row.get("id")), safe_id(row.get("origin_group"))
        if id_ in query_ids or id_ in ids:
            raise ValueError("Duplicate or overlapping recording/query ID.")
        query_ids.add(id_)
        query_permission(row)
        expected = row.get("expected_reference_ids")
        if (not isinstance(expected, list) or len(expected) > MAX_EXPECTED
                or any(not isinstance(item, str) or item not in ids for item in expected)
                or len(set(expected)) != len(expected)):
            raise ValueError("Expected IDs must be unique indexed recording IDs or an empty list.")
        if row.get("condition") not in CONDITIONS:
            raise ValueError("Use a declared evaluation condition.")
        if len(expected) > 1 and row["condition"] not in ("multi_source", "layered"):
            raise ValueError("Label multi-source queries as multi_source or layered.")
        if row["condition"] in ("unrelated", "silence") and expected:
            raise ValueError("Unknown negative controls cannot have expected references.")
        # Every origin group must refer to the same expected source set. This
        # enables group-level reporting without assuming repeated clips are independent.
        group_expected = tuple(sorted(expected))
        if group in groups and groups[group] != group_expected:
            raise ValueError("A query origin group must have consistent source labels.")
        groups[group] = group_expected
        windows = row.get("source_windows_seconds", {})
        if not isinstance(windows, dict) or not set(windows).issubset(expected):
            raise ValueError("Source-window IDs must be expected recording IDs.")
        for window in windows.values():
            if (not isinstance(window, list) or len(window) != 2
                    or any(type(v) not in (int, float) or not 0 <= v <= 600 for v in window)
                    or window[0] >= window[1]):
                raise ValueError("Use finite source windows [start, end], in recording seconds.")
    return references, queries


def coverage(row, reference_info):
    """Operator-declared source windows, not inferred or guaranteed alignment."""
    expected, windows = row["expected_reference_ids"], row.get("source_windows_seconds", {})
    if not expected:
        return "not_applicable"
    inside = []
    for id_, (start, end) in windows.items():
        info = reference_info[id_]
        if end > info["duration_seconds"] + .001:
            raise ValueError("Declared source window extends beyond reference duration.")
        excerpt_start = info["metric_start_seconds"]
        excerpt_end = min(info["duration_seconds"], excerpt_start+MAX_REFERENCE_SECONDS)
        inside.append(start >= excerpt_start and end <= excerpt_end+.001)
    if len(windows) != len(expected):
        return "unreported"
    return "inside" if all(inside) else "outside_or_partial"


def prediction(result, method):
    """Keep ambiguity distinct from an accepted top result; no scores as probabilities."""
    if method == "exact":
        suggestions = [safe_id(x["id"]) for x in result["matches"]]
        accepted = suggestions[0] if result["status"] == "match" and suggestions else None
    else:
        candidate = result.get("candidate")
        suggestions = [safe_id(candidate["id"])] if candidate else []
        accepted = suggestions[0] if result["status"] == "candidate" and suggestions else None
    return {"status": result["status"], "accepted_id": accepted, "suggestions": suggestions}


def summarize(rows, method):
    """Count exact top-1, ambiguity, false candidates and multi-source coverage.

    A suggestion is not necessarily accepted. In particular, ambiguous exact
    matches remain suggestions; unknown clips with suggestions are NOT rejected.
    """
    counts = dict(known=0, unknown=0, correct_at_1=0, wrong_at_1=0,
                  inconclusive_known=0, unknown_rejected=0, unknown_with_suggestions=0,
                  unknown_accepted=0, known_with_correct_suggestion=0,
                  multi_source_queries=0, multi_source_all_suggested=0,
                  expected_sources_total=0, expected_sources_suggested=0,
                  unexpected_sources_suggested=0, ambiguous=0)
    groups = {}
    for row in rows:
        expected = set(row["expected_reference_ids"])
        result = row[method]
        suggestions = set(result["suggestions"])
        accepted = result["accepted_id"]
        counts["ambiguous"] += int(result["status"] == "ambiguous")
        if expected:
            counts["known"] += 1
            key = "inconclusive_known" if accepted is None else "correct_at_1" if accepted in expected else "wrong_at_1"
            counts[key] += 1
            counts["known_with_correct_suggestion"] += int(bool(expected & suggestions))
            counts["expected_sources_total"] += len(expected)
            counts["expected_sources_suggested"] += len(expected & suggestions)
            counts["unexpected_sources_suggested"] += len(suggestions-expected)
            if len(expected) > 1:
                counts["multi_source_queries"] += 1
                counts["multi_source_all_suggested"] += int(expected.issubset(suggestions))
            good = accepted in expected
        else:
            counts["unknown"] += 1
            counts["unknown_rejected" if not suggestions else "unknown_with_suggestions"] += 1
            counts["unknown_accepted"] += int(accepted is not None)
            good = not suggestions
        # Group-level counts are conservative: all clips in a source group
        # must satisfy the top-1/rejection criterion, not simply one lucky hit.
        group = row["origin_group"]
        item = groups.setdefault(group, {"known": bool(expected), "all_good": True})
        item["all_good"] &= good
    counts["known_origin_groups"] = sum(item["known"] for item in groups.values())
    counts["known_groups_all_correct"] = sum(item["known"] and item["all_good"] for item in groups.values())
    counts["unknown_origin_groups"] = sum(not item["known"] for item in groups.values())
    counts["unknown_groups_all_rejected"] = sum(not item["known"] and item["all_good"] for item in groups.values())
    return counts


def run(manifest_path, output=DEFAULT_OUTPUT):
    manifest_path, output = Path(manifest_path).resolve(), Path(output).resolve()
    if output.exists() or output.suffix.lower() != ".json":
        raise ValueError("Choose a new private report JSON path.")
    if not manifest_path.is_file():
        raise ValueError("Manifest must be a regular file.")
    with manifest_path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES+1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Manifest exceeds its size limit.")
    manifest_digest = sha256(raw).hexdigest()
    data = json.loads(raw)
    reference_entries, queries = validate_manifest(data)
    rows = []
    # Never use a public API route, the default fingerprint index or an admin DSN.
    with TemporaryDirectory(prefix="cr8-authorized-eval-") as temporary:
        root = Path(temporary)
        private = root/"prepared"
        summary = prepare(manifest_path, private)
        # Confirm that the reference importer consumed the planned manifest.
        with manifest_path.open("rb") as stream:
            if sha256(stream.read(MAX_MANIFEST_BYTES+1)).hexdigest() != manifest_digest:
                raise ValueError("Manifest changed during preparation; review and retry.")
        records = reviewed_batch(private/"batch.json", summary["batch_sha256"])
        offsets = {entry["id"]: entry.get("metric_start_seconds", 0) for entry in reference_entries}
        information = {row["id"]: {"duration_seconds": row["duration_seconds"],
                                   "metric_start_seconds": offsets[row["id"]]}
                       for row in records}
        seen_digests = {r["source_sha256"] for r in records}
        # Freeze the same numeric model for every query. No training or fitting.
        with MODEL_PATH.open("rb") as stream:
            model_bytes = stream.read(MAX_MODEL_BYTES+1)
        if len(model_bytes) > MAX_MODEL_BYTES:
            raise ValueError("Model artifact exceeds its size limit.")
        model_digest = sha256(model_bytes).hexdigest()
        model_snapshot = root/"model.json"
        model_snapshot.write_bytes(model_bytes)
        catalogue = load_catalogue(private/"metric_catalogue.json", load_model(model_snapshot))
        index = root/"index.sqlite3"
        append_local(index, records)
        for row in queries:
            scope = coverage(row, information)
            path = local_wav(manifest_path.parent, row.get("file"))
            with path.open("rb") as stream:
                query = stream.read(MAX_QUERY_BYTES+1)
            if len(query) > MAX_QUERY_BYTES:
                raise ValueError("Query WAV exceeds the online API request size.")
            digest = sha256(query).hexdigest()
            if digest in seen_digests:
                raise ValueError("Exact duplicate reference/query file; use a distinct test clip.")
            seen_digests.add(digest)
            audio, rate = read_pcm_wav(query)
            start = perf_counter()
            exact = prediction(recognise(index, fingerprint_audio(audio, rate)), "exact")
            exact["ms"] = round((perf_counter()-start)*1000, 3)
            start = perf_counter()
            metric = prediction(catalogue.identify(audio, rate), "metric")
            metric["ms"] = round((perf_counter()-start)*1000, 3)
            rows.append({"id": row["id"], "origin_group": row["origin_group"],
                         "condition": row["condition"],
                         "expected_reference_ids": row["expected_reference_ids"],
                         "metric_excerpt_scope": scope, "exact": exact, "metric": metric})
    report = {"schema_version": 1, "dataset_kind": data["dataset_kind"],
              "manifest_sha256": manifest_digest, "model_sha256": model_digest,
              "reference_count": len(reference_entries), "query_count": len(rows),
              "metric_reference_limit_seconds": MAX_REFERENCE_SECONDS,
              "summary": {method: summarize(rows, method) for method in METHODS},
              "conditions": {condition: {method: summarize([r for r in rows if r["condition"] == condition], method)
                                         for method in METHODS}
                             for condition in sorted({r["condition"] for r in rows})},
              "metric_excerpt_scope": {scope: {method: summarize([r for r in rows if r["metric_excerpt_scope"] == scope], method)
                                                for method in METHODS}
                                       for scope in sorted({r["metric_excerpt_scope"] for r in rows})},
              "rows": rows}
    # Only pseudonymous IDs, labels and scores are retained. No artist names,
    # filenames, audio, fingerprints, or permission evidence in the report.
    payload = json.dumps(report, indent=2, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidental replacement of an existing study.
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload+"\n")
    except OSError:
        output.unlink(missing_ok=True)
        raise
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        report = run(args.manifest, args.output)
    except (ValueError, KeyError, TypeError, OSError):
        # No secret or private path/rights evidence in CLI diagnostics.
        parser.exit(1, "Private evaluation failed. Check schema, permission notes, IDs, WAV bounds, duplicate files and output path.\n")
    print(json.dumps({key: report[key] for key in ("dataset_kind", "reference_count", "query_count", "summary")}, indent=2))


if __name__ == "__main__":
    main()
