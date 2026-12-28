"""Small Siamese embedding network with shared weights and contrastive loss.

Training uses NumPy and explicit backpropagation (CPU only). Inference consumes
numeric arrays, not pickle/code. An embedding represents a short patch, NOT
identity, a copyright decision, or a probability of a sample relationship.
"""
from dataclasses import dataclass

import numpy as np

from src.metric_features import DESCRIPTOR_DIM, EMBED_DIM, HIDDEN_DIM


def _norm(x):
    return np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-7)


@dataclass(frozen=True)
class Embedding:
    mean: np.ndarray
    scale: np.ndarray
    w1: np.ndarray
    b1: np.ndarray
    w2: np.ndarray
    b2: np.ndarray

    def encode(self, descriptors):
        x = np.asarray(descriptors, dtype=np.float32)
        if x.ndim != 2 or x.shape[1] != DESCRIPTOR_DIM or not np.isfinite(x).all():
            raise ValueError("Invalid patch descriptor matrix.")
        standardized = (x - self.mean) / self.scale
        z = np.tanh(standardized @ self.w1 + self.b1) @ self.w2 + self.b2
        return z / _norm(z)


def train_embedding(anchors, partners, same, *, seed=5201, epochs=70):
    """Fit the two tied branches; pairs are constructed from training sources.

    L = squared distance for positive pairs, or max(0, margin-distance)^2
    for negatives. Both branches update the same weights. Standardization and
    all optimization state are estimated exclusively from the training split.
    """
    a, b = np.asarray(anchors, np.float32), np.asarray(partners, np.float32)
    y = np.asarray(same, np.float32)
    if a.shape != b.shape or a.ndim != 2 or a.shape[1] != DESCRIPTOR_DIM or y.shape != (len(a),):
        raise ValueError("Invalid contrastive training pairs.")
    if not len(a) or not np.isfinite(a).all() or not np.isfinite(b).all() or set(y) != {0, 1}:
        raise ValueError("Both finite positive and negative pairs are required.")
    x = np.concatenate((a, b))
    mean = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), .025)
    a, b = (a-mean)/scale, (b-mean)/scale
    rng = np.random.default_rng(seed)
    params = [rng.normal(0, 1/np.sqrt(DESCRIPTOR_DIM), (DESCRIPTOR_DIM, HIDDEN_DIM)).astype(np.float32),
              np.zeros(HIDDEN_DIM, np.float32),
              rng.normal(0, 1/np.sqrt(HIDDEN_DIM), (HIDDEN_DIM, EMBED_DIM)).astype(np.float32),
              np.zeros(EMBED_DIM, np.float32)]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step, loss = 0, 0.

    def forward(x):
        w1, b1, w2, b2 = params
        h = np.tanh(x @ w1 + b1)
        z = h @ w2 + b2
        norm = _norm(z)
        return h, z/norm, norm

    def backward(x, h, e, norm, gradient):
        # Jacobian of unit-length normalization, followed by tanh and affine.
        g = (gradient - e * np.sum(gradient * e, axis=1, keepdims=True)) / norm
        gh = (g @ params[2].T) * (1-h*h)
        return [x.T @ gh, gh.sum(axis=0), h.T @ g, g.sum(axis=0)]

    for _ in range(epochs):
        shuffled = rng.permutation(len(a))
        total = 0.
        for start in range(0, len(a), 64):
            ids = shuffled[start:start+64]
            left, right, positive = a[ids], b[ids], y[ids, None]
            hl, el, nl = forward(left)
            hr, er, nr = forward(right)
            diff = el-er
            distance = _norm(diff)
            gap = np.maximum(1.15-distance, 0)
            total += float(np.sum(positive*distance**2+(1-positive)*gap**2))
            gradient = (2*positive-2*(1-positive)*gap/distance)*diff/len(ids)
            gradients = [g1+g2 for g1, g2 in zip(backward(left, hl, el, nl, gradient),
                                                backward(right, hr, er, nr, -gradient))]
            # Adam with a fixed learning rate, no holdout-driven early stopping.
            step += 1
            for i, g in enumerate(gradients):
                first[i] = .9*first[i]+.1*g
                second[i] = .999*second[i]+.001*g*g
                params[i] -= .002*(first[i]/(1-.9**step))/(np.sqrt(second[i]/(1-.999**step))+1e-8)
        loss = total/len(a)
    return Embedding(mean, scale, *params), float(loss)
