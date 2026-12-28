"""Reproducible, source-disjoint synthetic study of CR8 DIG's V2 engine.

Training and calibration never read holdout signals. The final evaluation is
explicitly separate and scores the frozen artifact, not a newly fitted model.
No protected music or externally fetched recordings are used.
"""
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve

from src.acoustic_features import SAMPLE_RATE
from src.sample_lab import LabSource, SOURCES, ARTIST, render, quantized
from src.sample_transforms import transform, mix_at_snr
from src.ml_features import chroma
from src.ml_runtime import Catalogue as OldCatalogue, Reference, load_ranker
from src.metric_features import robust_chroma, patch_descriptor, PATCH_FRAMES, PATCH_STEP
from src.metric_network import train_embedding
from src.metric_runtime import (MODEL_ID, MODEL_PATH, FEATURE_NAMES, SHORTLIST,
                                MetricReference, MetricCatalogue, Retriever, load_model)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / ".cr8dig" / "metric-study"
RECIPES = ("sequence", "pluck", "chord", "bass")
DEMO_TITLES = ("Ochre Sequence", "Citrine Resonance", "Alabaster Layers", "Obsidian Pulse",
               "Sienna Sequence", "Quartz Resonance", "Agate Layers", "Bronze Pulse",
               "Cobalt Sequence", "Moonstone Resonance", "Ivory Layers", "Slate Pulse",
               "Copper Sequence", "Tourmaline Resonance", "Mica Layers", "Basalt Pulse")
# Freeze the partitions before model fitting. Every split consists of original
# independent source seeds; even the unknown negatives are split disjointly.
PARTITIONS = {"train": (21000, 16, 8), "calibration": (26000, 24, 24),
              "holdout": (27000, 32, 20), "scale": (24000, 128, 0),
              "demo": (25000, 16, 0)}
VARIANTS = ("clean", "speed_up", "slow_down", "chopped", "looped", "layered", "room12", "room6")
NEGATIVES = VARIANTS  # include chopped/looped out-of-library controls
STARTS = (2, 7)
SECONDS = 6


def sources(split):
    base, known, unknown = PARTITIONS[split]
    group = [LabSource(f"cr8-v2-{split}-{i:03d}", DEMO_TITLES[i] if split == "demo" else f"{split.title()} {i+1:03d}", base+i,
                       RECIPES[i % len(RECIPES)]) for i in range(known+unknown)]
    return group[:known], group[known:]


def room_channel(audio, seed, snr):
    """Different deterministic room impulse responses, band limits and noise.

    This simulates channels, not actual phones. The lower-SNR condition tests
    rejection when a source is heavily masked.
    """
    rng = np.random.default_rng(seed)
    ir = np.zeros(int(.15*SAMPLE_RATE), np.float32)
    ir[0] = 1
    for delay, gain in zip(rng.uniform(.009, .13, 4), rng.uniform(-.25, .30, 4)):
        ir[int(delay*SAMPLE_RATE)] += gain
    room = fftconvolve(audio, ir, mode="full")[:len(audio)]
    band = butter(3, (rng.uniform(100, 280), rng.uniform(3200, 5300)), btype="bandpass",
                  fs=SAMPLE_RATE, output="sos")
    filtered = sosfilt(band, room)
    mixed = mix_at_snr(filtered, rng.normal(0, 1, len(audio)), snr)
    return (mixed/max(1., np.max(np.abs(mixed))/.98)).astype(np.float32)


def variant(audio, name, seed):
    if name.startswith("room"):
        return room_channel(audio, seed, int(name[4:]))
    return transform(audio, name, seed=seed)


def clean_audio(source):
    return quantized(render(source), 30)


def refs_for(group):
    return [MetricReference(s.id, s.title, ARTIST, None, robust_chroma(clean_audio(s), SAMPLE_RATE))
            for s in group]


def patch_pairs():
    """Positive pairs are the same short excerpt transformed independently.

    Negatives use an unrelated source of the same synthesis recipe when
    possible, so the network cannot solve the task by instrument alone.
    """
    group, _ = sources("train")
    anchors, transformed, identities = [], [], []
    for source in group:
        audio = clean_audio(source)
        for start in (1, 3, 5, 7, 9):
            clip = audio[start*SAMPLE_RATE:(start+3)*SAMPLE_RATE]
            anchor = patch_descriptor(robust_chroma(clip, SAMPLE_RATE))
            for j, name in enumerate(("clean", "speed_up", "slow_down", "room12", "room6", "layered")):
                q = variant(clip, name, source.seed*1000+start*20+j)
                anchors.append(anchor)
                transformed.append(patch_descriptor(robust_chroma(q, SAMPLE_RATE)))
                identities.append((source.id, source.recipe))
    rng = np.random.default_rng(5203)
    negative = []
    for identity, recipe in identities:
        pool = [i for i, (other, kind) in enumerate(identities) if other != identity and kind == recipe]
        negative.append(transformed[int(rng.choice(pool))])
    n = len(anchors)
    return (np.array(anchors+anchors), np.array(transformed+negative), np.array([1]*n+[0]*n))


def queries(split, full=False):
    known, unknown = sources(split)
    extra = ("pitch_up", "pitch_down", "stretch_fast", "stretch_slow") if full else ()
    for source in (*known, *unknown):
        audio = clean_audio(source)
        positive = source in known
        variants = VARIANTS + extra if positive else NEGATIVES
        for start in STARTS:
            clip = audio[start*SAMPLE_RATE:(start+SECONDS)*SAMPLE_RATE]
            for j, name in enumerate(variants):
                q = variant(clip, name, source.seed*1000+start*20+j)
                yield source.id if positive else None, name, f"{source.id}-{start}-{name}", quantized(q)
    for j, kind in enumerate(("silence", "noise", "percussion", "tone", "colored_noise")):
        from src.sample_transforms import percussion
        rng = np.random.default_rng(PARTITIONS[split][0]+900+j)
        noise = (np.zeros(SECONDS*SAMPLE_RATE, np.float32) if j == 0 else
                 rng.normal(0, .04, SECONDS*SAMPLE_RATE) if j == 1 else
                 percussion(SECONDS*SAMPLE_RATE, SAMPLE_RATE, rng)*.04 if j == 2 else
                 .08*np.sin(2*np.pi*313*np.arange(SECONDS*SAMPLE_RATE)/SAMPLE_RATE) if j == 3 else
                 sosfilt(butter(2, (100, 1400), btype="bandpass", fs=SAMPLE_RATE, output="sos"),
                         rng.normal(0, .04, SECONDS*SAMPLE_RATE)))
        yield None, kind, f"{split}-{kind}", quantized(noise)


def examples(split, retriever, *, full=False):
    for expected, name, identifier, audio in queries(split, full):
        start = perf_counter()
        query = robust_chroma(audio, SAMPLE_RATE)
        ids, features = retriever.features(query)
        yield {"expected": expected, "variant": name, "query_id": identifier, "ids": ids,
               "features": features, "silent": np.max(np.abs(audio)) < 1e-4,
               "ms": (perf_counter()-start)*1000}


def rank_rows(examples_, decision):
    for e in examples_:
        scores = decision(e["features"])
        order = np.argsort(-scores, kind="stable")
        top, second = order[:2]
        yield {"expected": e["expected"], "variant": e["variant"], "query_id": e["query_id"],
               "prediction": e["ids"][top], "shortlisted": e["expected"] in e["ids"],
               "score": -1e6 if e["silent"] else float(scores[top]),
               "margin": 0. if e["silent"] else float(scores[top]-scores[second]), "ms": e["ms"]}


def evaluate(rows, threshold, margin):
    counts = dict(known=0, unknown=0, correct=0, wrong=0, missed=0, false_accepts=0,
                  correct_rejections=0, shortlist_hits=0)
    for row in rows:
        accepted = row["score"] >= threshold and row["margin"] >= margin
        if row["expected"] is None:
            counts["unknown"] += 1
            counts["false_accepts" if accepted else "correct_rejections"] += 1
        else:
            counts["known"] += 1
            counts["shortlist_hits"] += int(row["shortlisted"])
            counts["correct" if accepted and row["prediction"] == row["expected"] else
                   "wrong" if accepted else "missed"] += 1
    return counts


def calibrate(rows):
    """Calibration only: choose a conservative absolute-score and gap gate.

    Predeclared slack compensates modestly for the small calibration set; it
    is not a statistical guarantee. Never lower after inspecting holdout.
    """
    scores = np.array([r["score"] for r in rows])
    margins = np.array([r["margin"] for r in rows])
    positive = np.array([r["expected"] is not None and r["expected"] == r["prediction"] for r in rows])
    best = None
    # Require positive classifier evidence as an absolute floor. A large
    # margin between two bad candidates is insufficient. After the first
    # study's failure, this policy was fixed before the new calibration and
    # entirely separate holdout sources were created.
    for threshold in np.unique(np.r_[np.maximum(scores, 0.), max(0., scores.max()+1)]):
        selected = scores >= threshold
        bad = selected & ~positive
        # Any wrong or unknown top candidate must be below the final margin.
        margin = max(1., float(margins[bad].max()+.25) if bad.any() else 1.)
        threshold = float(threshold)+.25
        good = int(np.sum(positive & (scores >= threshold) & (margins >= margin)))
        choice = (good, margin, threshold)
        if best is None or choice > best:
            best = choice
    return best[2], best[1]


def fit(output, model_path):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    import sklearn
    output.mkdir(parents=True, exist_ok=True)
    a, b, positive = patch_pairs()
    embedding, loss = train_embedding(a, b, positive)
    print(f"Contrastive pairs: {len(a)}, final training loss: {loss:.4f}", flush=True)
    train_refs = refs_for(sources("train")[0])
    x, y = [], []
    for e in examples("train", Retriever(train_refs, embedding)):
        x.append(e["features"])
        y.extend(int(e["expected"] == i) for i in e["ids"])
    x, y = np.concatenate(x), np.array(y)
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(class_weight="balanced", max_iter=500, random_state=5205).fit(scaler.transform(x), y)
    decision = lambda values: model.decision_function(scaler.transform(values))
    print(f"Supervised reranker pairs: {len(y)}; calibrating without holdout", flush=True)
    calibration = list(rank_rows(examples("calibration", Retriever(refs_for(sources("calibration")[0]), embedding)), decision))
    threshold, margin = calibrate(calibration)
    artifact = {"schema_version": 1, "model_id": MODEL_ID, "feature_names": list(FEATURE_NAMES),
                "patch_frames": PATCH_FRAMES, "patch_step": PATCH_STEP, "shortlist": SHORTLIST,
                "network": {key: value.tolist() for key, value in asdict(embedding).items()},
                "ranker": {"mean": scaler.mean_.tolist(), "scale": np.maximum(scaler.scale_, .00001).tolist(),
                           "weights": model.coef_[0].tolist(), "intercept": float(model.intercept_[0]),
                           "threshold": threshold, "margin": margin},
                "training": {"partitions": {key: PARTITIONS[key] for key in ("train", "calibration")},
                             "contrastive_pairs": len(a), "pair_count": len(y), "loss": loss,
                             "versions": {"numpy": np.__version__, "sklearn": sklearn.__version__}}}
    # Serialize data only; the runtime validates shapes and dimensions.
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_text(json.dumps(artifact, allow_nan=False, separators=(",", ":"))+"\n", encoding="utf-8")
    load_model(model_path)
    stats = evaluate(calibration, threshold, margin)
    (output/"calibration.json").write_text(json.dumps({"summary": stats, "rows": calibration}, indent=2), encoding="utf-8")
    print("Calibration:", stats, "threshold", threshold, "margin", margin, flush=True)


def holdout(output, model_path, full=False):
    """No optimizer or threshold tuning is reachable from this function."""
    embedding, ranker = load_model(model_path)
    group, _ = sources("holdout")
    ref = refs_for(group)
    retriever = Retriever(ref, embedding)
    # Full scan of the same larger corpus using frozen V1 parameters is a
    # generous comparator; production V1 is limited to eight references.
    old = OldCatalogue("V1 full-scan comparator", tuple(Reference(s.id, s.title, ARTIST, None,
                       chroma(clean_audio(s), SAMPLE_RATE)) for s in group), load_ranker())
    rows = []
    for expected, name, identifier, audio in queries("holdout", full):
        start = perf_counter()
        query = robust_chroma(audio, SAMPLE_RATE)
        ids, features = retriever.features(query)
        item = next(rank_rows([{"expected": expected, "variant": name, "query_id": identifier,
             "ids": ids, "features": features, "silent": np.max(np.abs(audio)) < 1e-4,
             "ms": (perf_counter()-start)*1000}], ranker.scores))
        start = perf_counter()
        candidate = old.identify(audio, SAMPLE_RATE)["candidate"]
        item["v1"] = candidate["id"] if candidate else None
        item["v1_ms"] = (perf_counter()-start)*1000
        rows.append(item)
    stats = evaluate(rows, ranker.threshold, ranker.margin)
    old_rows = [{**r, "prediction": r["v1"], "shortlisted": True, "score": float(r["v1"] is not None),
                 "margin": 1.} for r in rows]
    report = {"model_sha256": sha256(model_path.read_bytes()).hexdigest(), "split": PARTITIONS["holdout"],
              "full": full, "v2": stats, "v1": evaluate(old_rows, 1., 1.),
              "conditions": {name: {"v2": evaluate([r for r in rows if r["variant"] == name and r["expected"]], ranker.threshold, ranker.margin),
                                     "v1": evaluate([r for r in old_rows if r["variant"] == name and r["expected"]], 1., 1.)}
                             for name in sorted({r["variant"] for r in rows})},
              "median_ms": {"v1": float(np.median([r["v1_ms"] for r in rows])),
                            "v2": float(np.median([r["ms"] for r in rows]))}, "rows": rows}
    output.mkdir(parents=True, exist_ok=True)
    (output/"holdout.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("rows", "conditions")}, indent=2), flush=True)
    for name, condition in report["conditions"].items():
        if condition["v2"]["known"]:
            print(name, condition["v1"]["correct"], condition["v2"]["correct"], "/", condition["v2"]["known"], flush=True)
    return report


def build_demo_catalogue():
    # Runtime path avoids sklearn imports/training. These are fresh demo
    # fixtures, not a rehearsal on the hidden holdout.
    group = (*SOURCES, *sources("demo")[0])
    return MetricCatalogue("CR8 DIG original-signal V2 lab", refs_for(group), *load_model())



def demo_seed(output):
    """Prepare original-signal expansion; never connect to a hosted database."""
    from tempfile import TemporaryDirectory
    from src.demo_index import write_demo
    from src.reference_import import prepare, reviewed_batch, append_sql
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="cr8-metric-seed-") as temporary:
        root = Path(temporary)
        entries = []
        for s in sources("demo")[0]:
            file = s.id+".wav"
            write_demo(root/file, render(s))
            entries.append({"id": s.id, "title": s.title, "artist": ARTIST, "file": file,
                            "rights": {"basis": "original", "indexing_authorized": True,
                                       "evidence": "Deterministic original CR8 DIG lab signal; no existing music."}})
        manifest = root/"manifest.json"
        manifest.write_text(json.dumps({"label": "CR8 DIG V2 original expansion", "references": entries}), encoding="utf-8")
        summary = prepare(manifest, output/"prepared")
    rows = reviewed_batch(output/"prepared/batch.json", summary["batch_sha256"])
    sql = append_sql(rows)
    (output/"append.sql").write_text(sql, encoding="utf-8")
    print(json.dumps({**summary, "sql_bytes": len(sql.encode()),
                      "ids": [r["id"] for r in rows]}, indent=2), flush=True)


def scale_study(output, model_path):
    embedding, _ = load_model(model_path)
    group, _ = sources("scale")
    start = perf_counter()
    refs = refs_for(group)
    build_seconds = perf_counter()-start
    query = robust_chroma(variant(clean_audio(group[3])[2*SAMPLE_RATE:8*SAMPLE_RATE], "room12", 24667), SAMPLE_RATE)
    rows = []
    for n in (8, 32, 64, 128):
        retrieval = Retriever(refs[:n], embedding)
        start = perf_counter()
        selected = retrieval.shortlist(query)
        coarse_ms = (perf_counter()-start)*1000
        start = perf_counter()
        ids, _ = retrieval.features(query)
        rows.append({"references": n, "patch_vectors": len(retrieval.vectors), "vector_bytes": retrieval.vectors.nbytes,
                     "coarse_ms": coarse_ms, "rerank_ms": (perf_counter()-start)*1000,
                     "candidate_count": len(selected), "correct_shortlisted": group[3].id in ids})
    output.mkdir(parents=True, exist_ok=True)
    (output/"scaling.json").write_text(json.dumps({"source_feature_seconds": build_seconds, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("train", "holdout", "scale", "demo-seed-sql"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--model", type=Path, help="Defaults to a private training output or the frozen runtime model.")
    parser.add_argument("--full", action="store_true", help="Add independent pitch and tempo conditions using librosa.")
    args = parser.parse_args()
    if args.action == "train":
        fit(args.output, args.model or args.output/"model.json")
    elif args.action == "holdout":
        holdout(args.output, args.model or MODEL_PATH, args.full)
    elif args.action == "scale":
        scale_study(args.output, args.model or MODEL_PATH)
    else:
        demo_seed(args.output)
