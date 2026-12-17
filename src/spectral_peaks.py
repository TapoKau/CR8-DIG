import numpy as np
import matplotlib.pyplot as plt

from scipy.ndimage import maximum_filter


def extract_spectral_peaks(
    spectrogram,
    neighborhood_size=15,
    min_amplitude=-40
):
    """
    Extract significant local maxima
    from an audio spectrogram.
    """

    local_maximum = maximum_filter(
        spectrogram,
        size=neighborhood_size
    )

    peaks = spectrogram == local_maximum

    significant_peaks = (
        peaks & (spectrogram > min_amplitude)
    )

    frequency_indices, time_indices = np.where(
        significant_peaks
    )

    return frequency_indices, time_indices


def plot_constellation(
    frequency_indices,
    time_indices,
    sample_rate,
    n_fft=2048,
    hop_length=512
):
    """
    Visualise the extracted spectral peaks.
    """

    frequencies = (
        frequency_indices * sample_rate / n_fft
    )

    times = (
        time_indices * hop_length / sample_rate
    )

    plt.figure(figsize=(12, 6))

    plt.scatter(
        times,
        frequencies,
        s=8,
        color="#9B392D"
    )

    plt.title("CR8 DIG - Acoustic Constellation")
    plt.xlabel("Time (seconds)")
    plt.ylabel("Frequency (Hz)")

    plt.ylim(0, 2000)

    plt.tight_layout()
    plt.show()