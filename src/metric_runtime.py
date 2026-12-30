"""Read-only, bounded V2 retrieval: learned patch shortlist + alignment rerank.

Only trusted numeric model/catalogue artifacts are loaded at startup. The
public endpoint cannot train, fetch remote music, or add reference recordings.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.ml_features import pair_features, FEATURE_NAMES as ALIGNMENT_NAMES
from src.metric_features import (robust_chroma, patches, DESCRIPTOR_DIM, EMBED_DIM,
                                 HIDDEN_DIM, PATCH_FRAMES, PATCH_STEP)
from src.metric_network import Embedding
from src.ml_runtime import read_json, metadata, label, numeric, MAX_FRAMES

MODEL_ID = "cr8-siamese-patch-v2.1"
MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "metric_v2.json"
FEATURE_NAMES = (*ALIGNMENT_NAMES, "embedding_mean", "embedding_peak")
MAX_REFS = 128
SHORTLIST = 16
MAX_MODEL_BYTES = 512 * 1024
MAX_CATALOG_BYTES = 16 * 1024 * 1024
MAX_REFERENCE_SECONDS = 30


def array(value, shape):
    """Strict dimensions and finite numeric JSON, without executable loaders."""
    try:
        x = np.asarray(value)
        if x.shape != shape or x.dtype.kind not in "iuf" or not np.isfinite(x).all() or np.any((x < -1e6) | (x > 1e6)):
            raise ValueError
        x = x.astype(np.float32)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Invalid metric model array.") from None
    x.setflags(write=False)
    return x


@dataclass(frozen=True)
class PairRanker:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float
    threshold: float
    margin: float

    def scores(self, features):
        return ((features-self.mean)/self.scale) @ self.weights + self.intercept


def load_model(path=MODEL_PATH):
    data = read_json(path, MAX_MODEL_BYTES)
    try:
        if (data["schema_version"] != 1 or data["model_id"] != MODEL_ID
                or data["feature_names"] != list(FEATURE_NAMES)
                or data["patch_frames"] != PATCH_FRAMES or data["patch_step"] != PATCH_STEP
                or data["shortlist"] != SHORTLIST):
            raise ValueError("Incompatible metric model contract.")
        network = data["network"]
        embedding = Embedding(array(network["mean"], (DESCRIPTOR_DIM,)),
                              array(network["scale"], (DESCRIPTOR_DIM,)),
                              array(network["w1"], (DESCRIPTOR_DIM, HIDDEN_DIM)),
                              array(network["b1"], (HIDDEN_DIM,)),
                              array(network["w2"], (HIDDEN_DIM, EMBED_DIM)),
                              array(network["b2"], (EMBED_DIM,)))
        pair = data["ranker"]
        dim = (len(FEATURE_NAMES),)
        ranker = PairRanker(array(pair["mean"], dim), array(pair["scale"], dim),
                            array(pair["weights"], dim), numeric(pair["intercept"]),
                            numeric(pair["threshold"]), numeric(pair["margin"]))
        if np.any(embedding.scale < .00001) or np.any(ranker.scale < .00001) or ranker.margin < 1 or ranker.threshold < 0:
            raise ValueError("Invalid model scaling or rejection margin.")
        return embedding, ranker
    except (KeyError, TypeError, OverflowError):
        raise ValueError("Invalid metric model artifact.") from None


@dataclass(frozen=True)
class MetricReference:
    id: str
    title: str
    artist: str
    musicbrainz_id: str | None
    frames: np.ndarray


class Retriever:
    """Vectorized cosine shortlist; the expensive full alignment is capped at K.

    Exact patch search is appropriate for a small catalogue. Grouped vectors
    avoid an R×K Python loop; an approximate vector database can replace this
    interface later if measured catalogue/latency budgets require it.
    """
    def __init__(self, references, embedding):
        self.references = tuple(references)
        if not 2 <= len(self.references) <= MAX_REFS or len({r.id for r in self.references}) != len(self.references):
            raise ValueError("Metric catalogue requires 2–128 unique references.")
        self.embedding = embedding
        vectors = [embedding.encode(patches(ref.frames, multiscale=True)) for ref in self.references]
        self.offsets = np.cumsum([0, *[len(v) for v in vectors[:-1]]])
        self.vectors = np.concatenate(vectors)
        self.vectors.setflags(write=False)
        self.offsets.setflags(write=False)

    def shortlist(self, query, limit=SHORTLIST):
        """Return ranked IDs and two cosine evidence measures per reference."""
        q = self.embedding.encode(patches(query))
        if not len(q):
            return []
        # Reduce contiguous patches of each recording to the strongest match
        # for each query patch. This lets a short sample be anywhere in a track.
        similarities = q @ self.vectors.T
        grouped = np.maximum.reduceat(similarities, self.offsets, axis=1)
        avg, peak = grouped.mean(axis=0), grouped.max(axis=0)
        order = np.argsort(-(.7*avg+.3*peak), kind="stable")[:limit]
        return [(int(i), float(avg[i]), float(peak[i])) for i in order]

    def features(self, query, limit=SHORTLIST):
        selected = self.shortlist(query, limit)
        ids = [self.references[i].id for i, _, _ in selected]
        values = [np.append(pair_features(self.references[i].frames, query), [mean, peak])
                  for i, mean, peak in selected]
        return ids, np.asarray(values, dtype=np.float32)


def input_quality(audio):
    """A simple recording-quality hint, NOT an estimate of background noise.

    RMS measures very low level; near-full-scale samples indicate possible
    clipping. It adds no data collection or processing outside the API.
    """
    x = np.asarray(audio, dtype=np.float32)
    if np.mean(np.abs(x) >= .999) >= .01:
        return "clipped"
    if np.sqrt(np.mean(x.astype(np.float64)**2)) < .0056:  # about -45 dBFS
        return "quiet"
    return "normal"


class MetricCatalogue:
    def __init__(self, name, references, embedding, ranker):
        self.label, self.ranker = name, ranker
        self.retriever = Retriever(references, embedding)
        self.references = self.retriever.references
        self.by_id = {r.id: r for r in self.references}

    def identify(self, audio, rate):
        result = {"method": "metric_ml", "model_id": MODEL_ID, "catalogue": self.label,
                  "indexed_recordings": len(self.references), "status": "inconclusive", "candidate": None,
                  "input_quality": input_quality(audio)}
        # Silence isn't evidence. Preserve a distinct unknown outcome instead
        # of forcing the nearest embedding to become an accepted match.
        if np.max(np.abs(audio)) < 1e-4:
            return result
        query = robust_chroma(audio, rate)
        if not len(query) or not np.any(query):
            return result
        ids, features = self.retriever.features(query)
        scores = self.ranker.scores(features)
        order = np.argsort(-scores, kind="stable")
        top, second = order[:2]
        score, margin = float(scores[top]), float(scores[top]-scores[second])
        if score < self.ranker.threshold or margin < self.ranker.margin:
            return result
        ref = self.by_id[ids[top]]
        return {**result, "status": "candidate", "candidate": {"id": ref.id, "title": ref.title,
                "artist": ref.artist, "musicbrainz_id": ref.musicbrainz_id,
                "decision_score": round(score, 4), "score_margin": round(margin, 4)}}


def load_catalogue(path, model=None):
    data = read_json(path, MAX_CATALOG_BYTES)
    try:
        if data["schema_version"] != 1 or data["model_id"] != MODEL_ID:
            raise ValueError("Invalid metric catalogue version.")
        entries = data["references"]
        if not isinstance(entries, list) or not 2 <= len(entries) <= MAX_REFS:
            raise ValueError("Metric catalogue requires 2–128 references.")
        refs = []
        for entry in entries:
            id_, title, artist, mbid = metadata(entry)
            rows = entry["chroma"]
            if not isinstance(rows, list) or not 2 <= len(rows) <= MAX_FRAMES:
                raise ValueError("Invalid metric catalogue duration.")
            frames = array(rows, (len(rows), 12))
            norms = np.linalg.norm(frames, axis=1)
            if np.any(frames < 0) or np.any(frames > 1.00001) or not np.any(frames) or np.any((norms > 1e-6) & (np.abs(norms-1) > 1e-4)):
                raise ValueError("Invalid metric chroma normalization.")
            refs.append(MetricReference(id_, title, artist, mbid, frames))
        return MetricCatalogue(label(data["label"]), refs, *(model or load_model()))
    except (KeyError, TypeError, OverflowError):
        raise ValueError("Invalid metric catalogue artifact.") from None


def configured_catalogue(env):
    """V2 is independently opt-in. No inference request can initiate training."""
    path = env.get("CR8_DIG_METRIC_CATALOG")
    demo = env.get("CR8_DIG_METRIC_DEMO", "0")
    if demo not in ("0", "1") or (path and demo == "1"):
        raise ValueError("Choose either a metric catalogue file or the metric demo.")
    if path:
        return load_catalogue(path)
    if demo == "1":
        from src.metric_study import build_demo_catalogue
        return build_demo_catalogue()
    return None
