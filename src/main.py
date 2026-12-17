
from src.load_music import (
    load_audio,
    get_audio_information
)

from src.audio_analysis import (
    detect_dominant_frequency,
    detect_multiple_frequencies,
    plot_spectrum
)

from src.spectrogram import plot_spectrogram

def main():
    print("=" * 45)
    print("CR8 DIG")
    print("Sound leaves traces.")
    print("=" * 45)

    file_path = input(
        "Enter the audio file path: "
    ).strip().strip('"')

    try:
        audio, sample_rate = load_audio(file_path)

        information = get_audio_information(
            audio,
            sample_rate
        )

        print("\nAudio successfully loaded!")

        for key, value in information.items():
            print(f"{key}: {value}")

        dominant = detect_dominant_frequency(
            audio,
            sample_rate
        )

        print(
            f"\nDominant frequency: {dominant:.2f} Hz"
        )

        detected = detect_multiple_frequencies(
            audio,
            sample_rate
        )

        print("\nSignificant frequency peaks:")

        for frequency in detected[:20]:
            print(f"{frequency:.2f} Hz")

        print("\n1. View frequency spectrum")
        print("2. View spectrogram")
        print("3. View both")
        print("4. Exit")

        choice = input("Choose an option: ")

        if choice == "1":
            plot_spectrum(audio, sample_rate)

        elif choice == "2":
            plot_spectrogram(audio, sample_rate)

        elif choice == "3":
            plot_spectrum(audio, sample_rate)
            plot_spectrogram(audio, sample_rate)

        elif choice == "4":
            print("Thank you for using CR8 DIG.")

        else:
            print("Invalid option.")

    except Exception as error:
        print(f"Error: {error}")

if __name__ == "__main__":
    main()