from src.generate_mixed_audio import generate_mixed_audio

from src.spectrogram import create_spectrogram

from src.spectral_peaks import (
    extract_spectral_peaks,
    plot_constellation
)

def main():

    audio, sample_rate = generate_mixed_audio()

    spectrogram = create_spectrogram(
        audio,
        sample_rate
    )

    frequencies, times = extract_spectral_peaks(
        spectrogram
    )

    print("CR8 DIG - Spectral Peak Analysis")
    print("--------------------------------")

    print("Original data points:", spectrogram.size)

    print("Detected peaks:", len(frequencies))

    print("First 10 frequency indices:", frequencies[:10])

    print("First 10 time indices:", times[:10])

    plot_constellation(
        frequencies,
        times,
        sample_rate
    )

if __name__ == "__main__":
    main()