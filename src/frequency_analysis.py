
import numpy as np
from scipy.signal import find_peaks
import matplotlib.pyplot as plt

def calculate_spectrum(audio, sample_rate):
    fft_result = np.fft.rfft(audio)

    magnitudes = np.abs(fft_result)

    frequencies = np.fft.rfftfreq(
        len(audio),
        d=1 / sample_rate
    )

    return frequencies, magnitudes

def detect_dominant_frequency(audio, sample_rate):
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
    frequencies, magnitudes = calculate_spectrum(
        audio,
        sample_rate
    )

    maximum = np.max(magnitudes)

    if maximum == 0:
        return []

    peaks, properties = find_peaks(
        magnitudes,
        height=maximum * threshold
    )

    detected = frequencies[peaks]

    return detected.tolist()

def plot_spectrum(audio, sample_rate):
    frequencies, magnitudes = calculate_spectrum(
        audio,
        sample_rate
    )

    plt.figure(figsize=(12, 4))

    plt.plot(frequencies, magnitudes)

    plt.xlim(0, 2000)
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("Magnitude")
    plt.title("CR8 DIG - Frequency Spectrum")
    plt.grid(True)
    plt.tight_layout()
    plt.show()