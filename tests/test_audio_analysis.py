
import numpy as np
import pytest

from src.generate_audio import generate_audio

from src.generate_mixed_audio import (
    generate_mixed_audio
)

from src.audio_analysis import (
    detect_dominant_frequency,
    detect_multiple_frequencies
)

@pytest.mark.parametrize(
    "frequency",
    [220, 440, 880, 1320]
)
def test_dominant_frequency(frequency):
    audio, sample_rate = generate_audio(
        frequency=frequency
    )

    detected = detect_dominant_frequency(
        audio,
        sample_rate
    )

    assert abs(detected - frequency) < 1

def test_multiple_frequencies():
    audio, sample_rate = generate_mixed_audio()

    detected = detect_multiple_frequencies(
        audio,
        sample_rate
    )

    expected = [440, 880, 1320]

    for frequency in expected:
        assert any(
            abs(result - frequency) < 1
            for result in detected
        )

def test_volume_change():
    audio, sample_rate = generate_audio(
        frequency=440,
        amplitude=0.1
    )

    detected = detect_dominant_frequency(
        audio,
        sample_rate
    )

    assert abs(detected - 440) < 1

def test_silent_audio():
    audio = np.zeros(44100)

    detected = detect_multiple_frequencies(
        audio,
        44100
    )

    assert detected == []