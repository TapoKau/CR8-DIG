"""Permission boundary and private benchmark integration using original fixtures."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from src.acoustic_features import SAMPLE_RATE
from src.authorized_eval import coverage, local_wav, prediction, run, summarize, validate_manifest
from src.demo_index import make_demo, write_demo


REFERENCE_RIGHTS = {"basis": "original", "indexing_authorized": True, "evidence": "Private test note"}
QUERY_RIGHTS = {"basis": "original", "evaluation_authorized": True, "evidence": "Private test note"}


def manifest():
    return {"schema_version": 1, "dataset_kind": "synthetic_fixture", "label": "Private fixture",
            "references": [{"id": "r1", "title": "Private name", "artist": "Private artist",
                            "file": "first.wav", "rights": dict(REFERENCE_RIGHTS)},
                           {"id": "r2", "title": "Private name 2", "artist": "Private artist",
                            "file": "second.wav", "rights": dict(REFERENCE_RIGHTS)}],
            "queries": [
                {"id": "q1", "origin_group": "g1", "condition": "clean", "file": "inside.wav",
                 "expected_reference_ids": ["r1"], "source_windows_seconds": {"r1": [2, 8]}, "rights": dict(QUERY_RIGHTS)},
                {"id": "q2", "origin_group": "g1", "condition": "clean", "file": "outside.wav",
                 "expected_reference_ids": ["r1"], "source_windows_seconds": {"r1": [33, 39]}, "rights": dict(QUERY_RIGHTS)},
                {"id": "q3", "origin_group": "g2", "condition": "silence", "file": "silence.wav",
                 "expected_reference_ids": [], "rights": dict(QUERY_RIGHTS)}]}


class AuthorizedEvaluationTests(unittest.TestCase):
    def test_manifest_permission_and_labels(self):
        validate_manifest(manifest())
        for edit in ("permission", "unknown_id", "duplicate", "group", "invalid_window"):
            data = manifest()
            if edit == "permission":
                data["queries"][0]["rights"]["evaluation_authorized"] = False
            elif edit == "unknown_id":
                data["queries"][0]["expected_reference_ids"] = ["missing"]
            elif edit == "duplicate":
                data["queries"][1]["id"] = "q1"
            elif edit == "group":
                data["queries"][1]["expected_reference_ids"] = ["r2"]
                data["queries"][1].pop("source_windows_seconds")
            else:
                data["queries"][0]["source_windows_seconds"]["r1"] = [3, float("inf")]
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                validate_manifest(data)

    def test_coverage(self):
        info = {"r1": {"duration_seconds": 45., "metric_start_seconds": 0}}
        data = manifest()
        self.assertEqual(coverage(data["queries"][0], info), "inside")
        self.assertEqual(coverage(data["queries"][1], info), "outside_or_partial")
        self.assertEqual(coverage(data["queries"][2], info), "not_applicable")
        row = copy.deepcopy(data["queries"][0])
        row.pop("source_windows_seconds")
        self.assertEqual(coverage(row, info), "unreported")
        row["source_windows_seconds"] = {"r1": [42, 46]}
        with self.assertRaises(ValueError):
            coverage(row, info)

    def test_path_escape(self):
        with TemporaryDirectory() as root, TemporaryDirectory() as other:
            external = Path(other)/"external.wav"
            external.touch()
            with self.assertRaises(ValueError):
                local_wav(Path(root), str(external))
            with self.assertRaises(ValueError):
                local_wav(Path(root), "../external.wav")

    def test_ambiguity_and_multi_source_scoring(self):
        ambiguous = prediction({"status": "ambiguous", "matches": [{"id": "r1"}, {"id": "r2"}]}, "exact")
        self.assertIsNone(ambiguous["accepted_id"])
        rows = [{"origin_group": "g1", "expected_reference_ids": ["r1", "r2"], "exact": ambiguous},
                {"origin_group": "g2", "expected_reference_ids": [], "exact": ambiguous}]
        totals = summarize(rows, "exact")
        self.assertEqual(totals["multi_source_all_suggested"], 1)
        self.assertEqual(totals["inconclusive_known"], 1)
        self.assertEqual(totals["unknown_with_suggestions"], 1)
        self.assertEqual(totals["unknown_rejected"], 0)
        self.assertEqual(totals["unknown_accepted"], 0)

    def test_offline_integration_and_duplicate_refusal(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = manifest()
            first = make_demo(99013, duration=44)
            second = make_demo(99014)
            write_demo(root/"first.wav", first)
            write_demo(root/"second.wav", second)
            write_demo(root/"inside.wav", first[2*SAMPLE_RATE:8*SAMPLE_RATE])
            write_demo(root/"outside.wav", first[33*SAMPLE_RATE:39*SAMPLE_RATE])
            write_demo(root/"silence.wav", np.zeros(6*SAMPLE_RATE))
            source, output = root/"manifest.json", root/"report.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            sentinel = root/"must-not-touch.sqlite3"
            with patch.dict("os.environ", {"CR8_DIG_INDEX": str(sentinel)}):
                report = run(source, output)
            # Actual local exact engine sees the full recording; V2 scope is
            # explicitly reported even if the V2 candidate is inconclusive.
            self.assertFalse(sentinel.exists())
            self.assertEqual(report["summary"]["exact"]["correct_at_1"], 2)
            self.assertEqual(report["summary"]["exact"]["unknown_rejected"], 1)
            self.assertEqual(report["summary"]["metric"]["unknown_rejected"], 1)
            self.assertEqual(report["rows"][1]["metric_excerpt_scope"], "outside_or_partial")
            payload = output.read_text()
            for private in ("Private name", "Private artist", "Private test note", "first.wav", "inside.wav"):
                self.assertNotIn(private, payload)
            with self.assertRaises(ValueError):
                run(source, output)
            data["queries"][0]["rights"]["evaluation_authorized"] = False
            source.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                run(source, root/"failed.json")
            self.assertFalse((root/"failed.json").exists())
            data["queries"][0]["rights"]["evaluation_authorized"] = True
            data["queries"][0]["file"] = "first.wav"
            source.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                run(source, root/"duplicate.json")
            self.assertFalse((root/"duplicate.json").exists())


if __name__ == "__main__":
    unittest.main()
