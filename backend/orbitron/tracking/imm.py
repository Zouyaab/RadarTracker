"""IMM filter: constant velocity (CV) + coordinated turn (CT, extended Kalman filter) + CV-high.

All models share the state [x, y, vx, vy, w], w = turn rate in rad/s (counter-clockwise
positive, maths convention). CV ignores w and drives it to zero; CT rotates the velocity:
  x' = x + (sin a / w) vx - ((1 - cos a) / w) vy,   y' = y + ((1 - cos a) / w) vx + (sin a / w) vy
  v' = Rot(a) v,  a = w dt
CT is nonlinear in w, so its covariance is propagated with the Jacobian (EKF).

IMM cycle: mix (c_j = sum_i PI_ij mu_i, mu_i|j = PI_ij mu_i / c_j), predict and update each
model, mu_j proportional to N(nu_j; 0, S_j) c_j, output the mu-weighted mixture.
"""
from __future__ import annotations

import math

import numpy as np

H5 = np.zeros((2, 5))
H5[0, 0] = H5[1, 1] = 1.0
I5 = np.eye(5)


def _sinc_terms(a: float, dt: float) -> tuple[float, float]:
    """Return (sin a / w, (1 - cos a) / w) with a = w dt, stable as w -> 0."""
    if abs(a) < 1e-4:
        return dt * (1 - a * a / 6.0), dt * (a / 2.0 - a**3 / 24.0)
    w = a / dt
    return math.sin(a) / w, (1.0 - math.cos(a)) / w


def ct_f(x: np.ndarray, dt: float) -> np.ndarray:
    """Coordinated-turn transition for state [x, y, vx, vy, w]."""
    w = x[4]
    a = w * dt
    s1, c1 = _sinc_terms(a, dt)
    ca, sa = math.cos(a), math.sin(a)
    return np.array([
        x[0] + s1 * x[2] - c1 * x[3],
        x[1] + c1 * x[2] + s1 * x[3],
        ca * x[2] - sa * x[3],
        sa * x[2] + ca * x[3],
        w,
    ])


def ct_jacobian(x: np.ndarray, dt: float) -> np.ndarray:
    """Jacobian of ct_f: analytic in position/velocity, central difference in w."""
    a = x[4] * dt
    s1, c1 = _sinc_terms(a, dt)
    ca, sa = math.cos(a), math.sin(a)
    F = np.array([
        [1, 0, s1, -c1, 0],
        [0, 1, c1, s1, 0],
        [0, 0, ca, -sa, 0],
        [0, 0, sa, ca, 0],
        [0, 0, 0, 0, 1],
    ], dtype=float)
    eps = 1e-5
    xp, xm = x.copy(), x.copy()
    xp[4] += eps
    xm[4] -= eps
    F[:, 4] = (ct_f(xp, dt) - ct_f(xm, dt)) / (2 * eps)
    F[4, 4] = 1.0
    return F


def _accel_q(dt: float, q: float) -> np.ndarray:
    a, b, c = dt**4 / 4.0, dt**3 / 2.0, dt**2
    Q = np.zeros((5, 5))
    Q[np.ix_([0, 2], [0, 2])] = q * np.array([[a, b], [b, c]])
    Q[np.ix_([1, 3], [1, 3])] = q * np.array([[a, b], [b, c]])
    return Q


class _Model5:
    """One EKF model on the shared 5-state."""

    def __init__(self, x: np.ndarray, P: np.ndarray, q: float, turn: bool, q_w: float):
        self.x, self.P = x.copy(), P.copy()
        self.q, self.turn, self.q_w = q, turn, q_w

    def predict(self, dt: float) -> None:
        if self.turn:
            F = ct_jacobian(self.x, dt)
            self.x = ct_f(self.x, dt)
            Q = _accel_q(dt, self.q)
            Q[4, 4] = self.q_w * dt
        else:
            F = np.eye(5)
            F[0, 2] = F[1, 3] = dt
            F[4, 4] = 0.0  # CV: turn rate collapses to zero
            self.x = F @ self.x
            Q = _accel_q(dt, self.q)
            Q[4, 4] = 1e-6
        self.P = F @ self.P @ F.T + Q
        self.P = 0.5 * (self.P + self.P.T)

    def innovation(self, z: np.ndarray, R: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return z - self.x[:2], self.P[:2, :2] + R

    def update(self, z: np.ndarray, R: np.ndarray) -> tuple[float, float]:
        """Joseph-form update; returns (d2, det S) for the model likelihood."""
        nu, S = self.innovation(z, R)
        Sinv = np.linalg.inv(S)
        K = self.P @ H5.T @ Sinv
        self.x = self.x + K @ nu
        A = I5 - K @ H5
        self.P = A @ self.P @ A.T + K @ R @ K.T
        self.P = 0.5 * (self.P + self.P.T)
        return float(nu @ Sinv @ nu), float(np.linalg.det(S))


class IMMFilter:
    """Three-model IMM: CV (quiet straight flight), CT (smooth turns, EKF), CV-high (erratic manoeuvres).

    Exposes the 4-state [x, y, vx, vy] like KalmanCV, plus turn_rate and mode_probs.
    """

    def __init__(
        self,
        x: np.ndarray,
        P: np.ndarray,
        q_cv: float = 0.1,
        q_ct: float = 0.5,
        q_w: float = 4e-4,
        q_mnv: float = 4.0,
        w_sigma0: float = 0.1,
        transition: np.ndarray | None = None,
    ):
        x5 = np.zeros(5)
        x5[:4] = x
        P5 = np.zeros((5, 5))
        P5[:4, :4] = P
        P5[4, 4] = w_sigma0**2
        self.models = [
            _Model5(x5, P5, q_cv, False, 0.0),
            _Model5(x5, P5, q_ct, True, q_w),
            _Model5(x5, P5, q_mnv, False, 0.0),
        ]
        self.PI = transition if transition is not None else np.array(
            [[0.94, 0.03, 0.03], [0.03, 0.94, 0.03], [0.03, 0.03, 0.94]]
        )
        self.mu = np.array([0.5, 0.25, 0.25])
        self._c = self.mu.copy()
        self._cache: tuple[np.ndarray, np.ndarray] | None = None

    def predict(self, dt: float) -> None:
        if dt <= 0:
            return
        self._cache = None
        n = len(self.models)
        c = np.maximum(self.PI.T @ self.mu, 1e-12)
        mix = (self.PI * self.mu[:, None]) / c[None, :]
        xs = [m.x.copy() for m in self.models]
        Ps = [m.P.copy() for m in self.models]
        for j, m in enumerate(self.models):
            x0 = sum(mix[i, j] * xs[i] for i in range(n))
            P0 = sum(mix[i, j] * (Ps[i] + np.outer(xs[i] - x0, xs[i] - x0)) for i in range(n))
            m.x, m.P = x0, P0
            m.predict(dt)
        self._c = c

    def innovation(self, z: np.ndarray, R: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        P = self.P
        return z - self.x[:2], P[:2, :2] + R

    def update(self, z: np.ndarray, R: np.ndarray) -> float:
        nu_c, S_c = self.innovation(z, R)
        nis = float(nu_c @ np.linalg.solve(S_c, nu_c))
        self._cache = None
        loglik = np.zeros(len(self.models))
        for j, m in enumerate(self.models):
            d2, det = m.update(z, R)
            loglik[j] = -0.5 * d2 - 0.5 * math.log(max(det, 1e-12))
        w = np.exp(loglik - loglik.max()) * self._c
        self.mu = w / w.sum()
        self.mu = np.clip(self.mu, 1e-4, 1.0)
        self.mu /= self.mu.sum()
        return nis

    def miss(self) -> None:
        self.mu = self._c.copy()
        self._cache = None

    def _combined(self) -> tuple[np.ndarray, np.ndarray]:
        """Mixture mean and covariance, cached until the next predict/update/miss."""
        if self._cache is None:
            x = sum(self.mu[j] * m.x for j, m in enumerate(self.models))
            P = sum(self.mu[j] * (m.P + np.outer(m.x - x, m.x - x)) for j, m in enumerate(self.models))
            self._cache = (x, P)
        return self._cache

    @property
    def x5(self) -> np.ndarray:
        return self._combined()[0]

    @property
    def P5(self) -> np.ndarray:
        return self._combined()[1]

    @property
    def x(self) -> np.ndarray:
        return self.x5[:4]

    @property
    def P(self) -> np.ndarray:
        return self.P5[:4, :4]

    @property
    def turn_rate(self) -> float:
        """Estimated turn rate of the CT model, rad/s (counter-clockwise positive)."""
        return float(self.models[1].x[4])

    @property
    def mode_probs(self) -> tuple[float, float, float]:
        """(cv, ct, manoeuvre) probabilities."""
        return float(self.mu[0]), float(self.mu[1]), float(self.mu[2])

    def predict_points(self, times: list[float]) -> list[tuple[float, float]]:
        """Future positions: follow the CT arc when the turn model dominates, else straight."""
        x5 = self.x5.copy()
        if self.mu[1] > 0.5:
            x5[4] = self.models[1].x[4]
        else:
            x5[4] = 0.0
        return [(float(p[0]), float(p[1])) for p in (ct_f(x5, t) for t in times)]
