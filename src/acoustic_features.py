"""Canonical audio settings for comparing recording and query fingerprints."""
from io import BytesIO
from math import gcd
import wave

import numpy as np
from scipy.signal import resample_poly
from scipy.fft import rfft
from scipy.ndimage import maximum_filter

from src.fingerprint import generate_fingerprints

SAMPLE_RATE = 22050
N_FFT = 2048
HOP_LENGTH = 512
MIN_QUERY_SECONDS = 3
MAX_QUERY_SECONDS = 15
MAX_REFERENCE_SECONDS = 600
MAX_QUERY_BYTES = 4 * 1024 * 1024


def read_pcm_wav(data, max_seconds=MAX_QUERY_SECONDS):
    """Read bounded, uncompressed 16-bit PCM WAV (mono or stereo)."""
    source = BytesIO(data) if isinstance(data, bytes) else str(data)
    try:
        with wave.open(source, "rb") as audio:
            channels = audio.getnchannels()
            rate = audio.getframerate()
            frames = audio.getnframes()
            if audio.getsampwidth() != 2 or channels not in (1, 2):
                raise ValueError("Use a 16-bit PCM WAV, mono or stereo.")
            if not 8000 <= rate <= 96000:
                raise ValueError("Use an audio sample rate from 8 to 96 kHz.")
            if not MIN_QUERY_SECONDS * rate <= frames <= max_seconds * rate:
                raise ValueError(f"Audio must be {MIN_QUERY_SECONDS}–{max_seconds} seconds long.")
            raw = audio.readframes(frames)
            if len(raw) != frames * channels * 2:
                raise ValueError("Incomplete WAV audio.")
    except (wave.Error, EOFError) as exc:
        raise ValueError("The file is not a supported 16-bit PCM WAV.") from exc
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    return samples.reshape(-1, channels).mean(axis=1), rate


def fingerprint_audio(audio, sample_rate):
    """Use the existing peak-pair hashes after standardising sample rate."""
    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim != 1 or not np.isfinite(samples).all() or not len(samples):
        raise ValueError("Expected a non-empty mono audio signal.")
    divisor = gcd(sample_rate, SAMPLE_RATE)
    if sample_rate != SAMPLE_RATE:
        samples = resample_poly(samples, SAMPLE_RATE // divisor, sample_rate // divisor)
    if len(samples) < N_FFT or np.max(np.abs(samples)) < 1e-4:
        return []
    # A centred Hann window reduces spectral leakage; identical settings
    # for reference and query make frequency bins and time offsets comparable.
    padded = np.pad(samples, N_FFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::HOP_LENGTH]
    window = np.hanning(N_FFT).astype(np.float32)
    magnitude = np.empty((N_FFT // 2 + 1, len(frames)), dtype=np.float32)
    # Process reference recordings in bounded FFT batches.
    for start in range(0, len(frames), 256):
        batch = frames[start:start + 256]
        magnitude[:, start:start + len(batch)] = np.abs(rfft(batch * window, axis=1)).T
    peak = max(float(magnitude.max()), 1e-8)
    np.maximum(magnitude, 1e-8, out=magnitude)
    magnitude /= peak
    np.log10(magnitude, out=magnitude)
    magnitude *= 20
    db = magnitude
    peaks = (db == maximum_filter(db, size=15)) & (db > -40)
    # Ignore DC/rumble and the least useful upper frequency region.
    peaks[:7, :] = False
    peaks[750:, :] = False
    frequencies, times = np.where(peaks)
    return generate_fingerprints(frequencies, times, fan_value=5,
                                 min_time_delta=1, max_time_delta=100)
