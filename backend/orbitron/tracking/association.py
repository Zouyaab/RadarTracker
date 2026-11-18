"""Global nearest neighbour association with a chi-square gate.

Cost d2_ij = nu_ij^T S_ij^-1 nu_ij (squared Mahalanobis distance). Pairs with d2 above the gate
get a large cost, scipy's Hungarian solver finds the minimum-cost assignment, and any assignment
still above the gate is discarded.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

BIG = 1e9


def mahalanobis_matrix(
    pred_pos: np.ndarray, pred_cov: np.ndarray, z: np.ndarray, R: np.ndarray
) -> np.ndarray:
    """Squared Mahalanobis distances, shape (T, M).

    pred_pos (T, 2), pred_cov (T, 2, 2), z (M, 2), R (M, 2, 2). S = P_pos + R, 2x2 inverse in closed form.
    """
    if len(pred_pos) == 0 or len(z) == 0:
        return np.zeros((len(pred_pos), len(z)))
    S = pred_cov[:, None, :, :] + R[None, :, :, :]
    nu = z[None, :, :] - pred_pos[:, None, :]
    a, b, c, d = S[..., 0, 0], S[..., 0, 1], S[..., 1, 0], S[..., 1, 1]
    det = np.maximum(a * d - b * c, 1e-12)
    n0, n1 = nu[..., 0], nu[..., 1]
    return (d * n0 * n0 - (b + c) * n0 * n1 + a * n1 * n1) / det


def gnn_assign(d2: np.ndarray, gate: float) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Return (pairs, unassigned_rows, unassigned_cols) for a squared-distance matrix."""
    n_rows, n_cols = d2.shape
    if n_rows == 0 or n_cols == 0:
        return [], list(range(n_rows)), list(range(n_cols))
    cost = np.where(d2 <= gate, d2, BIG)
    rows, cols = linear_sum_assignment(cost)
    pairs = [(int(r), int(c)) for r, c in zip(rows, cols) if d2[r, c] <= gate]
    used_r = {r for r, _ in pairs}
    used_c = {c for _, c in pairs}
    return pairs, [r for r in range(n_rows) if r not in used_r], [c for c in range(n_cols) if c not in used_c]
