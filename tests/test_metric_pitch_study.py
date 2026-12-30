"""Offline pitch/tempo transform boundary tests (no FFmpeg required in CI)."""
import unittest
from unittest.mock import patch

import numpy as np

from src.acoustic_features import SAMPLE_RATE
from src.metric_consensus_study import sources as consensus_sources
from src.metric_pitch_study import VARIANTS, rubberband, sources


class PitchStudyTests(unittest.TestCase):
    def test_distinct_pitch_and_tempo(self):
        up, tempo = VARIANTS["pitch_up"]
        self.assertAlmostEqual(up, 2 ** (3/12))
        self.assertEqual(tempo, 1)
        pitch, fast = VARIANTS["tempo_fast"]
        self.assertEqual(pitch, 1)
        self.assertEqual(fast, 1.15)

    def test_invalid_audio_never_starts_process(self):
        with patch("src.metric_pitch_study.subprocess.run") as run:
            for audio in (np.zeros(3*SAMPLE_RATE), np.zeros(7*SAMPLE_RATE),
                          np.full(4*SAMPLE_RATE, np.nan)):
                with self.assertRaises(ValueError):
                    rubberband(audio, "pitch_up")
            run.assert_not_called()

    def test_pitch_and_consensus_sources_disjoint(self):
        current = {s.seed for group in sources() for s in group}
        prior = {s.seed for group in consensus_sources() for s in group}
        self.assertFalse(current & prior)
