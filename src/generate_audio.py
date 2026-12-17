
from pathlib import Path
import numpy as np
from scipy.io.wavfile import write

BASE_DIR = Path(__file__).resolve().parent.parent

def generate_audio(
    frequency=440,
    amplitude=0.5,
    duration=3,
    sample_rate=44100
):
    time = np.arange(
        int(sample_rate * duration)
    ) / sample_rate

    audio = amplitude * np.sin(
        2 * np.pi * frequency * time
    )

    return audio.astype(np.float32), sample_rate

if __name__ == "__main__":
    audio, sample_rate = generate_audio()

    output_path = (
        BASE_DIR / "audio" / "originals" / "test_tone.wav"
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    write(output_path, sample_rate, audio)

    print("CR8 DIG - Audio Generator")
    print("Frequency: 440 Hz")
    print("Sample rate:", sample_rate)
    print("Total samples:", len(audio))
    print("Saved to:", output_path)