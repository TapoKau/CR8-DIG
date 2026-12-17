"""Offline, interpretable chroma-alignment features for supervised pair retrieval.

Feature positions are a versioned contract; changing them requires retraining.
No commercial audio, external model or inference service is required.
"""
import numpy as np
from scipy.signal import resample_poly, stft
from math import gcd

from src.acoustic_features import SAMPLE_RATE

FFT = 4096
HOP = 1024
TIME_POOL = 2
TEMPO_FACTORS = (0.85, 1.0, 1.15)
FEATURE_NAMES = (
    "global_alignment", "alignment_contrast", "local_median",
    "local_minimum", "local_maximum", "global_chroma", "query_chroma_variation",
)


def chroma(audio, rate):
    """Energy by pitch class, with soft weighting between adjacent semitones."""
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim != 1 or not len(x) or not np.isfinite(x).all():
        raise ValueError("Expected finite mono audio.")
    if rate != SAMPLE_RATE:
        divisor = gcd(rate, SAMPLE_RATE)
        x = resample_poly(x, SAMPLE_RATE // divisor, rate // divisor)
    if len(x) < FFT:
        x = np.pad(x, (0, FFT - len(x)))
    frequencies, _, spectrum = stft(x, fs=SAMPLE_RATE, nperseg=FFT,
                                    noverlap=FFT-HOP, window="hann")
    mask = (frequencies >= 110) & (frequencies <= 3500)
    # MIDI note number = 69 + 12 log2(f/440); modulo 12 removes octave information.
    midi = 69 + 12 * np.log2(frequencies[mask] / 440)
    bins = np.floor(midi).astype(int)
    fraction = midi - bins
    weight = np.zeros((12, len(bins)), dtype=np.float32)
    weight[bins % 12, np.arange(len(bins))] = 1-fraction
    weight[(bins+1) % 12, np.arange(len(bins))] = fraction
    magnitude = np.abs(spectrum[mask]).astype(np.float32)
    # Compress very strong partials without amplifying an exactly silent frame.
    values = (weight @ np.sqrt(magnitude)).T
    usable = len(values) // TIME_POOL * TIME_POOL
    values = values[:usable].reshape(-1, TIME_POOL, 12).mean(axis=1)
    return normalize(values)


def normalize(values):
    norms = np.linalg.norm(values, axis=-1, keepdims=True)
    return np.divide(values, norms, out=np.zeros_like(values), where=norms > 1e-8)


def stretch_frames(query, factor):
    """Align a query's chroma timeline with reference-duration hypotheses."""
    length = max(2, round(len(query) * factor))
    old = np.arange(len(query))
    new = np.linspace(0, len(query) - 1, length)
    return normalize(np.stack([np.interp(new, old, query[:, k]) for k in range(12)],
                              axis=1).astype(np.float32))


def alignment(reference, query):
    """Best mean cosine similarity and its contrast over plausible offsets.

    Check all 12 pitch-class rotations and three tempo hypotheses. No label
    information enters this calculation; reference and query are both audio.
    """
    best, contrast = 0., 0.
    for factor in TEMPO_FACTORS:
        stretched = stretch_frames(query, factor)
        length = len(stretched)
        if length > len(reference):
            continue
        windows = np.lib.stride_tricks.sliding_window_view(reference, length, axis=0)
        # Matmul batches offsets and pitch rotations; avoids Python loops per frame.
        windows = np.ascontiguousarray(windows).reshape(len(windows), -1)
        shifts = np.stack([np.roll(stretched, key, axis=1).T.reshape(-1)
                           for key in range(12)], axis=1)
        scores = (windows @ shifts) / length
        peak = float(scores.max())
        if peak > best:
            best = peak
            contrast = peak - float(np.median(scores))
    return best, contrast


def pair_features(reference, query):
    """Return interpretable evidence, NOT a probability or a final match."""
    if not len(query) or not len(reference) or not np.any(query):
        return np.zeros(len(FEATURE_NAMES), dtype=np.float32)
    whole, contrast = alignment(reference, query)
    # Independent pieces provide evidence even when a producer chops or loops audio.
    local = [alignment(reference, segment)[0] for segment in np.array_split(query, 3)
             if len(segment) >= 2]
    ref_hist = normalize(reference.mean(axis=0, keepdims=True))[0]
    q_hist = normalize(query.mean(axis=0, keepdims=True))[0]
    histogram = max(float(ref_hist @ np.roll(q_hist, key)) for key in range(12))
    variation = float(np.mean(np.std(query, axis=0)))
    return np.asarray([whole, contrast, np.median(local or [0]), min(local or [0]),
                       max(local or [0]), histogram, variation], dtype=np.float32)
