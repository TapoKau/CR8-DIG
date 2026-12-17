from src.generate_sequence import generate_sequence
from src.spectrogram import create_spectrogram
from src.spectral_peaks import extract_spectral_peaks
from src.fingerprint import generate_fingerprints
from src.recognition import RecognitionEngine

def fingerprint_audio(audio, sample_rate):

    spectrogram = create_spectrogram(
        audio,
        sample_rate
    )

    frequencies, times = extract_spectral_peaks(
        spectrogram
    )

    return generate_fingerprints(
        frequencies,
        times
    )

def main():

    engine = RecognitionEngine()

    audio, sample_rate = generate_sequence()

    reference = fingerprint_audio(
        audio,
        sample_rate
    )

    engine.register_recording(
        "CR8-DIG-001",
        reference
    )

    query_audio = audio[
        2 * sample_rate : 5 * sample_rate
    ]

    query = fingerprint_audio(
        query_audio,
        sample_rate
    )

    result = engine.recognise(query)

    print("CR8 DIG - Recognition Experiment")
    print("--------------------------------")

    print("Reference fingerprints:", len(reference))
    print("Query fingerprints:", len(query))

    if result:

        offset_seconds = (
            result["offset_frames"]
            * 512
            / sample_rate
        )

        print("Recording:", result["recording_id"])

        print(
            "Matching fingerprints:",
            result["matching_fingerprints"]
        )

        print(
            "Estimated offset:",
            round(offset_seconds, 2),
            "seconds"
        )

    else:

        print("No match found")

if __name__ == "__main__":
    main()