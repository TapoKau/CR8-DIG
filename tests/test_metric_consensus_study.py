"""Offline corroboration must only reject, never manufacture a candidate."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.metric_consensus_study import counts, evaluate_clip, sources
from src.metric_study import PARTITIONS


class ConsensusPolicyTests(unittest.TestCase):
    def setUp(self):
        self.ranker = SimpleNamespace(threshold=2., margin=3.)
        self.whole = {"id": "a", "score": 4., "margin": 4.}
        self.agrees = {"id": "a", "score": 1., "margin": 2.}
        self.disagrees = {"id": "b", "score": 5., "margin": 5.}

    def evaluate(self, evidence, frames=60):
        with patch("src.metric_consensus_study.robust_chroma",
                   return_value=np.ones((frames, 12))), \
             patch("src.metric_consensus_study.top_evidence",
                   side_effect=evidence) as score:
            result = evaluate_clip(None, self.ranker, np.ones(10))
        return result, score.call_count

    def test_consistent_windows(self):
        result, calls = self.evaluate([self.whole, self.agrees, self.agrees])
        self.assertEqual(calls, 3)
        self.assertEqual(result["baseline"], "a")
        self.assertEqual(result["one_window"], "a")
        self.assertEqual(result["two_windows"], "a")

    def test_disagreement_can_only_reject(self):
        result, _ = self.evaluate([self.whole, self.agrees, self.disagrees])
        self.assertEqual(result["one_window"], "a")
        self.assertIsNone(result["two_windows"])

    def test_rejected_full_clip_cannot_be_rescued(self):
        result, calls = self.evaluate([{"id": "a", "score": 1., "margin": 9.}])
        self.assertEqual(calls, 1)
        self.assertIsNone(result["baseline"])
        self.assertIsNone(result["one_window"])
        self.assertIsNone(result["two_windows"])

    def test_short_windows_are_not_evidence(self):
        result, calls = self.evaluate([self.whole], frames=40)
        self.assertEqual(calls, 1)
        self.assertIsNone(result["one_window"])
        self.assertIsNone(result["two_windows"])

    def test_seed_partition_is_fresh(self):
        known, unknown = sources()
        seeds = {s.seed for s in (*known, *unknown)}
        self.assertEqual(len(seeds), len(known)+len(unknown))
        for first, k, u in PARTITIONS.values():
            self.assertFalse(seeds.intersection(range(first, first+k+u)))

    def test_count_unknown_separately(self):
        rows = [{"expected": "a", "baseline": "a"},
                {"expected": "a", "baseline": None},
                {"expected": "a", "baseline": "b"},
                {"expected": None, "baseline": "a"},
                {"expected": None, "baseline": None}]
        self.assertEqual(counts(rows, "baseline"),
                         dict(known=3, unknown=2, correct=1, missed=1, wrong=1,
                              false_accepts=1, correct_rejections=1))
