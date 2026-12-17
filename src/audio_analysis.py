import numpy as np
import matplotlib.pyplot as plt

from scipy.signal import find_peaks

def calculate_spectrum(audio, sample_rate):
    """
    Convert audio from the time domain
    into the frequency domain.
    """

    fft_values = np.fft.rfft(audio)

    magnitudes = np.abs(fft_values)

    frequencies = np.fft.rfftfreq(
        len(audio),
        d=1 / sample_rate
    )

    return frequencies, magnitudes

def detect_dominant_frequency(audio, sample_rate):
    """
    Identify the strongest frequency
    present in an audio signal.
    """

    frequencies, magnitudes = calculate_spectrum(
        audio,
        sample_rate
    )

    dominant_index = np.argmax(magnitudes)

    return float(frequencies[dominant_index])

def detect_multiple_frequencies(
    audio,
    sample_rate,
    threshold=0.1
):
    """
    Identify significant frequency peaks
    within an audio signal.
    """

    frequencies, magnitudes = calculate_spectrum(
        audio,
        sample_rate
    )

    maximum_magnitude = np.max(magnitudes)

    if maximum_magnitude == 0:
        return []

    minimum_height = maximum_magnitude * threshold

    peaks, _ = find_peaks(
        magnitudes,
        height=minimum_height
    )

    return frequencies[peaks].tolist()

def plot_spectrum(audio, sample_rate):
    """
    Visualise the frequency spectrum.
    """

    frequencies, magnitudes = calculate_spectrum(
        audio,
        sample_rate
    )

    plt.figure(figsize=(12, 5))

    plt.plot(frequencies, magnitudes)

    plt.title("CR8 DIG - Frequency Spectrum")
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("Magnitude")

    plt.xlim(0, 2000)

    plt.grid(True)
    plt.tight_layout()
    plt.show()