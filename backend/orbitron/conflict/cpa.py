"""Closest point of approach (CPA) and conflict probability.

With relative position dr = pB - pA and relative velocity dv = vB - vA (straight flight):
  tcpa = clip(-(dr . dv) / |dv|^2, 0, horizon),  cpa = |dr + dv * tcpa|.
Probability of conflict: sample the relative state from N(xB - xA, PA + PB) and take the
fraction of samples whose CPA is below the separation minimum (seeded, vectorised Monte Carlo).
Sampling the full 4-D state propagates position and velocity uncertainty to the CPA time.
"""
from __future__ import annotations

import numpy as np


def cpa(dr: np.ndarray, dv: np.ndarray, horizon: float) -> tuple[float, float]:
    """Return (tcpa_s, cpa_m) for one pair."""
    t, d = cpa_batch(np.asarray(dr, float)[None, :], np.asarray(dv, float)[None, :], horizon)
    return float(t[0]), float(d[0])


def cpa_batch(dr: np.ndarray, dv: np.ndarray, horizon: float) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised CPA for arrays of shape (N, 2)."""
    vv = np.einsum("ij,ij->i", dv, dv)
    rv = np.einsum("ij,ij->i", dr, dv)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(vv > 1e-12, -rv / vv, 0.0)
    t = np.clip(t, 0.0, horizon)
    miss = dr + dv * t[:, None]
    return t, np.linalg.norm(miss, axis=1)


def conflict_probability(
    xa: np.ndarray,
    Pa: np.ndarray,
    xb: np.ndarray,
    Pb: np.ndarray,
    separation_m: float,
    horizon_s: float,
    rng: np.random.Generator,
    n_samples: int = 300,
) -> float:
    """P(cpa < separation) for two independent Gaussian track states [x, y, vx, vy]."""
    mean = np.asarray(xb, float)[:4] - np.asarray(xa, float)[:4]
    cov = np.asarray(Pa, float)[:4, :4] + np.asarray(Pb, float)[:4, :4]
    cov = 0.5 * (cov + cov.T) + np.eye(4) * 1e-6
    try:
        L = np.linalg.cholesky(cov)
    except np.linalg.LinAlgError:
        w, V = np.linalg.eigh(cov)
        L = V @ np.diag(np.sqrt(np.clip(w, 1e-9, None)))
    samples = mean[None, :] + rng.standard_normal((n_samples, 4)) @ L.T
    _, d = cpa_batch(samples[:, :2], samples[:, 2:], horizon_s)
    return float(np.mean(d < separation_m))
