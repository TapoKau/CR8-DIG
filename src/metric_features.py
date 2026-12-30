"""V2 DSP and compact, pitch-rotation invariant audio patch descriptors.

The Fourier and noise-floor operations are deterministic and offline. No audio
is downloaded. Only bounded arrays are passed to the learned retrieval model.
"""
from math import gcd
from functools import lru_cache

import numpy as np
from scipy.ndimage import maximum_filter1d
from scipy.signal import resample_poly, stft

from src.acoustic_features import SAMPLE_RATE
from src.ml_features import normalize, HOP, TIME_POOL

FFT = 4096
# 4 pooled time blocks × (7 circular Fourier magnitudes + 12 relative interval
# measurements) plus 7 whole-window magnitudes. No absolute key or clip ID.
DESCRIPTOR_DIM = 83
PATCH_FRAMES = 32  # approximately 3 seconds at the pooled STFT rate
PATCH_STEP = 10
EMBED_DIM = 24
HIDDEN_DIM = 64


@lru_cache(maxsize=1)
def _pitch_weights():
    frequencies = np.fft.rfftfreq(FFT, 1 / SAMPLE_RATE)
    mask = (frequencies >= 110) & (frequencies <= 4000)
    midi = 69 + 12 * np.log2(frequencies[mask] / 440)
    bins = np.floor(midi).astype(int)
    fraction = midi - bins
    weight = np.zeros((12, len(bins)), dtype=np.float32)
    weight[bins % 12, np.arange(len(bins))] = 1 - fraction
    weight[(bins + 1) % 12, np.arange(len(bins))] = fraction
    return mask, weight


def robust_chroma(audio, rate):
    """Soft spectral subtraction and tonal peak selection before chroma pooling.

    Stationary background spectra can dominate conventional sqrt-magnitude
    chroma. Estimate the per-frequency floor, then favor narrow spectral peaks
    over broadband percussion. This is not speech separation or guaranteed
    denoising; the independent holdout measures its effect.
    """
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim != 1 or not len(x) or not np.isfinite(x).all() or not 8000 <= rate <= 96000:
        raise ValueError("Expected finite mono audio at a supported sample rate.")
    if rate != SAMPLE_RATE:
        divisor = gcd(rate, SAMPLE_RATE)
        x = resample_poly(x, SAMPLE_RATE // divisor, rate // divisor)
    if len(x) < FFT:
        x = np.pad(x, (0, FFT - len(x)))
    _, _, spectrum = stft(x, fs=SAMPLE_RATE, nperseg=FFT, noverlap=FFT-HOP,
                           window="hann")
    mask, weight = _pitch_weights()
    magnitude = np.abs(spectrum[mask]).astype(np.float32)
    # Do not subtract the whole floor: sustained tonal components can appear
    # in many frames. Keep a small residual to avoid deleting those notes.
    floor = np.percentile(magnitude, 30, axis=1, keepdims=True).astype(np.float32)
    residual = np.maximum(magnitude - 1.6 * floor, 0) + .08 * magnitude
    peaks = residual >= maximum_filter1d(residual, size=5, axis=0)
    # Soft threshold relative to each frame's strongest tonal component.
    maximum = np.max(residual, axis=0, keepdims=True)
    prominent = np.maximum(residual - .06 * maximum, 0)
    tonal = np.sqrt(prominent) * (peaks * .85 + .15)
    values = (weight @ tonal.astype(np.float32)).T
    usable = len(values) // TIME_POOL * TIME_POOL
    return normalize(values[:usable].reshape(-1, TIME_POOL, 12).mean(axis=1))


def patch_descriptor(frames):
    """Describe ordered relative pitch content, invariant to cyclic key shifts.

    Fourier magnitude removes absolute pitch-class rotation. Adjacent-frame
    circular cross-correlations retain relative intervals and temporal order.
    Interpolation standardizes duration without reconstructing audio.
    """
    x = np.asarray(frames, dtype=np.float32)
    if x.ndim != 2 or x.shape[1] != 12 or not len(x) or not np.isfinite(x).all():
        raise ValueError("Expected a finite chroma patch.")
    grid = np.linspace(0, len(x) - 1, PATCH_FRAMES)
    x = normalize(np.stack([np.interp(grid, np.arange(len(x)), x[:, k])
                            for k in range(12)], axis=1).astype(np.float32))
    spectral = np.abs(np.fft.rfft(x, axis=1)).astype(np.float32)
    parts = []
    for block in np.array_split(np.arange(len(x)), 4):
        a = x[block[:-2]]
        b = x[block[2:]]
        relative = np.array([np.mean(np.sum(a * np.roll(b, k, axis=1), axis=1))
                             for k in range(12)], dtype=np.float32)
        parts.extend((spectral[block].mean(axis=0), relative))
    parts.append(spectral.mean(axis=0))
    return np.concatenate(parts).astype(np.float32)


def patches(frames, *, multiscale=False):
    """Bounded overlapping patches; extra reference scales allow tempo changes."""
    if not len(frames):
        return np.empty((0, DESCRIPTOR_DIM), dtype=np.float32)
    result = []
    scales = (27, 32, 37) if multiscale else (32,)
    for size in scales:
        actual = min(size, len(frames))
        starts = list(range(0, len(frames)-actual + 1, PATCH_STEP))
        last = len(frames) - actual
        if starts[-1] != last:
            starts.append(last)
        for start in starts:
            result.append(patch_descriptor(frames[start:start+actual]))
    return np.asarray(result, dtype=np.float32)
