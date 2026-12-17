
from pathlib import Path
import numpy as np
from scipy.io.wavfile import write

BASE_DIR = Path(__file__).resolve().parent.parent

def generate_mixed_audio():
    sample_rate = 44100
    duration = 3

    time = np.arange(
        sample_rate * duration
    ) / sample_rate

    wave1 = 0.5 * np.sin(
        2 * np.pi * 440 * time
    )

    wave2 = 0.3 * np.sin(
        2 * np.pi * 880 * time
    )

    wave3 = 0.2 * np.sin(
        2 * np.pi * 1320 * time
    )

    audio = wave1 + wave2 + wave3

    return audio.astype(np.float32), sample_rate

if __name__ == "__main__":
    audio, sample_rate = generate_mixed_audio()

    output_path = (
        BASE_DIR / "audio" / "originals" / "mixed_tone.wav"
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    write(output_path, sample_rate, audio)

    print("CR8 DIG - Mixed Audio Generator")
    print("Frequencies: 440, 880, 1320 Hz")
    print("Saved to:", output_path)