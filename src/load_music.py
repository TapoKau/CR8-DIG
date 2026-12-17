
from pathlib import Path
import librosa

def load_audio(file_path):
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Audio file not found: {path}"
        )

    audio, sample_rate = librosa.load(
        str(path),
        sr=None,
        mono=True
    )

    if len(audio) == 0:
        raise ValueError("Audio file is empty.")

    return audio, sample_rate

def get_audio_information(audio, sample_rate):
    return {
        "sample_rate": sample_rate,
        "total_samples": len(audio),
        "duration": len(audio) / sample_rate,
        "data_type": str(audio.dtype)
    }