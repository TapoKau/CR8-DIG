"""Bounded, read-only inference for a deliberately experimental sample catalogue.

The model is a trusted, versioned JSON artifact. No pickle, remote model lookup,
training, reference writes or audio persistence occurs in the HTTP process.
"""
from dataclasses import dataclass
import json
from pathlib import Path
from uuid import UUID

import numpy as np

from src.acoustic_features import SAMPLE_RATE
from src.ml_features import chroma, pair_features, FEATURE_NAMES, FFT, HOP, TIME_POOL, TEMPO_FACTORS

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "chroma_logistic_v1.json"
MODEL_ID = "cr8-chroma-logistic-v1"
MAX_REFERENCES = 8
MIN_REFERENCES = 2
MAX_REFERENCE_SECONDS = 30
# The centred STFT includes boundary frames; allow its final pooled frame.
MAX_FRAMES = (MAX_REFERENCE_SECONDS * SAMPLE_RATE // HOP + 3) // TIME_POOL + 1
MAX_CATALOG_BYTES = 2 * 1024 * 1024
MAX_MODEL_BYTES = 16 * 1024


def read_json(path, limit):
    """Read at most limit bytes, including on unusual/non-regular file paths."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("Expected a regular JSON artifact file.")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("JSON artifact exceeds the size limit.")
    try:
        return json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("Invalid JSON artifact.") from None


def numeric(value):
    if type(value) not in (int, float) or not np.isfinite(value) or abs(value) > 1e6:
        raise ValueError("Invalid numeric model parameter.")
    return float(value)


def vector(values):
    if not isinstance(values, list) or len(values) != len(FEATURE_NAMES):
        raise ValueError("Model feature dimension is incompatible.")
    result = np.array([numeric(x) for x in values], dtype=np.float64)
    result.setflags(write=False)
    return result


@dataclass(frozen=True)
class Ranker:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float
    threshold: float
    margin: float

    def scores(self, features):
        # Equivalent to StandardScaler.transform + LogisticRegression.decision_function.
        # sklearn is required during training, not inference. This is a logit,
        # not a calibrated probability or a percentage of certainty.
        x = np.asarray(features, dtype=np.float64)
        if x.ndim != 2 or x.shape[1] != len(FEATURE_NAMES) or not np.isfinite(x).all():
            raise ValueError("Invalid inference features.")
        return ((x - self.mean) / self.scale) @ self.weights + self.intercept


def load_ranker(path=MODEL_PATH):
    data = read_json(path, MAX_MODEL_BYTES)
    try:
        if (data["schema_version"] != 1 or data["model_id"] != MODEL_ID
                or data["feature_names"] != list(FEATURE_NAMES)
                or (data["fft"], data["hop"], data["pool"]) != (FFT, HOP, TIME_POOL)
                or data["tempo_factors"] != list(TEMPO_FACTORS)):
            raise ValueError("Model feature contract is incompatible.")
        params = data["model_parameters"]
        scale = vector(params["scale"])
        margin = numeric(data["rejection"]["margin"])
        if np.any(scale < 1e-8) or margin <= 0:
            raise ValueError("Invalid scale or rejection margin.")
        return Ranker(vector(params["mean"]), scale, vector(params["coefficients"]),
                      numeric(params["intercept"]), numeric(data["rejection"]["score"]), margin)
    except (KeyError, TypeError, OverflowError):
        raise ValueError("Invalid model artifact.") from None


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError("Invalid catalogue label.")
    return value.strip()


def metadata(entry):
    mbid = entry.get("musicbrainz_id")
    if mbid is not None:
        if not isinstance(mbid, str):
            raise ValueError("Invalid recording MBID.")
        mbid = str(UUID(mbid))
    return label(entry["id"]), label(entry["title"]), label(entry["artist"]), mbid


@dataclass(frozen=True)
class Reference:
    id: str
    title: str
    artist: str
    musicbrainz_id: str | None
    frames: np.ndarray


@dataclass(frozen=True)
class Catalogue:
    label: str
    references: tuple[Reference, ...]
    ranker: Ranker

    def identify(self, audio, rate):
        result = {"method": "experimental_ml", "model_id": MODEL_ID,
                  "catalogue": self.label, "indexed_recordings": len(self.references),
                  "status": "inconclusive", "candidate": None}
        # Chroma normalization can turn tiny noise into apparent evidence.
        # Reject silence before feature extraction, then reject degenerate features.
        if np.max(np.abs(audio)) < 1e-4:
            return result
        query = chroma(audio, rate)
        if not len(query) or not np.any(query):
            return result
        matrix = np.stack([pair_features(ref.frames, query) for ref in self.references])
        scores = self.ranker.scores(matrix)
        order = np.argsort(-scores, kind="stable")
        top, second = order[:2]
        score, margin = float(scores[top]), float(scores[top] - scores[second])
        # Require absolute evidence AND clear separation. A high score alone is
        # not enough if another catalogue item is just as plausible.
        if score < self.ranker.threshold or margin < self.ranker.margin:
            return result
        ref = self.references[top]
        return {**result, "status": "candidate",
                "candidate": {"id": ref.id, "title": ref.title, "artist": ref.artist,
                              "musicbrainz_id": ref.musicbrainz_id,
                              "decision_score": round(score, 4), "score_margin": round(margin, 4)}}


def load_catalogue(path, ranker=None):
    data = read_json(path, MAX_CATALOG_BYTES)
    try:
        if data["schema_version"] != 1 or data["model_id"] != MODEL_ID:
            raise ValueError("Catalogue feature contract is incompatible.")
        entries = data["references"]
        if not isinstance(entries, list) or not MIN_REFERENCES <= len(entries) <= MAX_REFERENCES:
            raise ValueError("Experimental catalogue must contain 2–8 references.")
        refs, ids = [], set()
        for entry in entries:
            id_, title, artist, mbid = metadata(entry)
            if id_ in ids:
                raise ValueError("Duplicate catalogue recording ID.")
            ids.add(id_)
            raw = entry["chroma"]
            if not isinstance(raw, list) or not 2 <= len(raw) <= MAX_FRAMES:
                raise ValueError("Catalogue frame count exceeds its limit.")
            if any(not isinstance(row, list) or len(row) != 12 or
                   any(type(x) not in (int, float) for x in row) for row in raw):
                raise ValueError("Expected 12 pitch classes per frame.")
            frames = np.asarray(raw, dtype=np.float32)
            if (not np.isfinite(frames).all() or np.any(frames < 0) or np.any(frames > 1.00001)
                    or not np.any(frames)):
                raise ValueError("Invalid catalogue chroma.")
            norms = np.linalg.norm(frames, axis=1)
            if np.any((norms > 1e-6) & (np.abs(norms - 1) > 1e-4)):
                raise ValueError("Catalogue chroma must be normalized.")
            frames.setflags(write=False)
            refs.append(Reference(id_, title, artist, mbid, frames))
        return Catalogue(label(data["label"]), tuple(refs), ranker or load_ranker())
    except (KeyError, TypeError, OverflowError):
        raise ValueError("Invalid catalogue artifact.") from None


def configured_catalogue(env):
    """Load an explicit admin artifact or the opt-in synthetic preview.

    The preview creates a bounded, deterministic fixture once at startup.
    A temporary directory is removed after validation; neither runtime
    requests nor the model can write to the acoustic database.
    """
    path = env.get("CR8_DIG_ML_CATALOG")
    demo = env.get("CR8_DIG_ML_DEMO", "0")
    if demo not in ("0", "1") or (path and demo == "1"):
        raise ValueError("Choose either a catalogue path or the synthetic demo.")
    if path:
        return load_catalogue(path)
    if demo == "1":
        from tempfile import TemporaryDirectory
        from src.sample_lab import build_catalogue_only
        with TemporaryDirectory(prefix="cr8-ml-preview-") as temporary:
            path = build_catalogue_only(Path(temporary) / "catalogue.json")
            return load_catalogue(path)
    return None
