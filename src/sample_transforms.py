"""Controlled audio transformations for the CR8 DIG recognition benchmark."""
from fractions import Fraction

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from src.acoustic_features import SAMPLE_RATE

# Fixed, pre-declared experiment settings, not learned or tuned parameters.
# Independent pitch/time transformations differ from resampling (vinyl speed).
TRANSFORMS = {
    "clean": {},
    "quiet": {"gain": 0.25},
    "noise_20db": {"snr_db": 20},
    "speed_up": {"rate": 1.15},
    "slow_down": {"rate": 0.85},
    "pitch_up": {"semitones": 3},
    "pitch_down": {"semitones": -3},
    "stretch_fast": {"rate": 1.15},
    "stretch_slow": {"rate": 0.85},
    "chopped": {"parts": 3, "order": [2, 0, 1]},
    "looped": {"segment_seconds": 2, "repetitions": 3},
    "layered": {"signal_to_backing_db": 0, "backing": "synthetic percussion"},
    "low_pass": {"cutoff_hz": 1200, "order": 6},
}


def rms(audio):
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))


def mix_at_snr(signal, backing, snr_db):
    """Set the backing's RMS so the signal-to-backing ratio is snr_db."""
    backing_rms = rms(backing)
    if backing_rms <= 1e-12:
        raise ValueError("Cannot mix a silent backing.")
    scale = rms(signal) / (backing_rms * 10 ** (snr_db / 20))
    return signal + backing * scale


def speed_change(audio, rate):
    # Playing a recording faster changes both pitch and duration.
    ratio = Fraction(str(rate)).limit_denominator(1000)
    return resample_poly(audio, ratio.denominator, ratio.numerator)


def percussion(length, sample_rate, rng):
    """An original drum-like backing; not another indexed recording."""
    backing = np.zeros(length, dtype=np.float32)
    beat = int(sample_rate * 0.37)
    window = np.arange(int(sample_rate * 0.13)) / sample_rate
    for start in range(0, length, beat):
        count = min(len(window), length - start)
        t = window[:count]
        kick = np.sin(2 * np.pi * (75 * t - 95 * t * t)) * np.exp(-30 * t)
        hat = rng.normal(0, 1, count) * np.exp(-52 * t)
        backing[start:start + count] += (0.65 * kick + 0.35 * hat).astype(np.float32)
    return backing


def transform(audio, name, *, sample_rate=SAMPLE_RATE, seed=0):
    """Return a transformed mono clip; identical input + seed is reproducible."""
    if name not in TRANSFORMS:
        raise ValueError(f"Unknown transformation: {name}")
    signal = np.asarray(audio, dtype=np.float32)
    if signal.ndim != 1 or not signal.size or not np.isfinite(signal).all():
        raise ValueError("Expected finite, non-empty mono audio.")
    params = TRANSFORMS[name]
    rng = np.random.default_rng(seed)

    if name == "clean":
        output = signal.copy()
    elif name == "quiet":
        output = signal * params["gain"]
    elif name == "noise_20db":
        output = mix_at_snr(signal, rng.normal(0, 1, len(signal)), params["snr_db"])
    elif name in ("speed_up", "slow_down"):
        output = speed_change(signal, params["rate"])
    elif name in ("pitch_up", "pitch_down"):
        # Pitch changes while nominal clip duration stays the same.
        from librosa.effects import pitch_shift
        output = pitch_shift(signal, sr=sample_rate, n_steps=params["semitones"])
    elif name in ("stretch_fast", "stretch_slow"):
        # Tempo changes while nominal pitch stays the same (phase vocoder).
        from librosa.effects import time_stretch
        output = time_stretch(signal, rate=params["rate"])
    elif name == "chopped":
        parts = np.array_split(signal, params["parts"])
        output = np.concatenate([parts[i] for i in params["order"]])
    elif name == "looped":
        segment_samples = sample_rate * params["segment_seconds"]
        if len(signal) < segment_samples:
            raise ValueError("Audio is too short to loop a two-second segment.")
        output = np.tile(signal[:segment_samples], params["repetitions"])
    elif name == "layered":
        output = mix_at_snr(signal, percussion(len(signal), sample_rate, rng),
                            params["signal_to_backing_db"])
    elif name == "low_pass":
        coefficients = butter(params["order"], params["cutoff_hz"], btype="lowpass",
                              fs=sample_rate, output="sos")
        output = sosfilt(coefficients, signal)
    else:
        raise ValueError(f"Unsupported transformation: {name}")

    output = np.asarray(output, dtype=np.float32)
    # Only prevent clipping; never peak-normalise a deliberate quiet clip.
    peak = float(np.max(np.abs(output)))
    if peak > 0.98:
        output *= 0.98 / peak
    if not np.isfinite(output).all():
        raise ValueError("Transformation produced a non-finite sample.")
    return output
