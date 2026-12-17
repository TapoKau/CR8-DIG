from src.generate_mixed_audio import generate_mixed_audio

from src.spectrogram import (
    create_spectrogram,
    plot_spectrogram
)

def main():

    audio, sample_rate = generate_mixed_audio()

    spectrogram = create_spectrogram(
        audio,
        sample_rate
    )

    print("CR8 DIG - Spectrogram Analysis")
    print("-------------------------------")

    print("Sample rate:", sample_rate)
    print("Audio shape:", audio.shape)
    print("Spectrogram shape:", spectrogram.shape)

    print("Frequency bins:", spectrogram.shape[0])
    print("Time frames:", spectrogram.shape[1])

    print("Minimum dB:", spectrogram.min())
    print("Maximum dB:", spectrogram.max())

    plot_spectrogram(audio, sample_rate)

if __name__ == "__main__":
    main()