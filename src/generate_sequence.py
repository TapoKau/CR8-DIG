import numpy as np


def generate_sequence(
    frequencies=(220, 440, 660, 880, 330, 550),
    sample_rate=44100
):

    segments = []

    for frequency in frequencies:

        time = np.arange(
            sample_rate
        ) / sample_rate

        wave = 0.5 * np.sin(
            2 * np.pi * frequency * time
        )

        segments.append(wave)

    audio = np.concatenate(segments)

    return audio.astype(np.float32), sample_rate