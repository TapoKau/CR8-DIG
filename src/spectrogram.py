
import numpy as np
import librosa
import librosa.display
import matplotlib.pyplot as plt

def create_spectrogram(audio, sample_rate):
    stft = librosa.stft(
        audio,
        n_fft=2048,
        hop_length=512
    )

    magnitude = np.abs(stft)

    decibels = librosa.amplitude_to_db(
        magnitude,
        ref=np.max
    )

    return decibels

def plot_spectrogram(audio, sample_rate):
    decibels = create_spectrogram(
        audio,
        sample_rate
    )

    plt.figure(figsize=(12, 6))

    librosa.display.specshow(
        decibels,
        sr=sample_rate,
        hop_length=512,
        x_axis="time",
        y_axis="log",
        cmap="magma"
    )

    plt.colorbar(format="%+2.0f dB")

    plt.title("CR8 DIG - Audio Spectrogram")

    plt.tight_layout()
    plt.show()