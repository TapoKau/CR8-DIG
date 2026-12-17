from src.generate_mixed_audio import (
    generate_mixed_audio
)

from src.spectrogram import (
    create_spectrogram
)

from src.spectral_peaks import (
    extract_spectral_peaks
)

from src.fingerprint import (
    generate_fingerprints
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

    fingerprints = generate_fingerprints(
        frequencies,
        times
    )

    print("CR8 DIG - Acoustic Fingerprints")
    print("--------------------------------")

    print("Spectral peaks:", len(frequencies))

    print("Total fingerprints:", len(fingerprints))

    print(
        "Unique hashes:",
        len({item[0] for item in fingerprints})
    )

    print("\nFirst 5 fingerprints:\n")

    for fingerprint, timestamp in fingerprints[:5]:

        print("Hash:", fingerprint)
        print("Time frame:", timestamp)
        print()

if __name__ == "__main__":
    main()