"""Constant-velocity Kalman filter, state [x, y, vx, vy].

Predict: x = F x, P = F P F^T + Q with F = [[I, dt I], [0, I]] and
Q = q * G G^T per axis, G = [dt^2/2, dt] (piecewise-constant white acceleration, q = sigma_a^2).
Update (position measurement z, covariance R): S = H P H^T + R, K = P H^T S^-1,
x += K (z - H x), Joseph form P = (I - K H) P (I - K H)^T + K R K^T.
"""
from __future__ import annotations

import math

import numpy as np

H = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
I4 = np.eye(4)


def cv_transition(dt: float) -> np.ndarray:
    F = np.eye(4)
    F[0, 2] = F[1, 3] = dt
    return F


def cv_process_noise(dt: float, q: float) -> np.ndarray:
    """Q = q [[dt^4/4, dt^3/2], [dt^3/2, dt^2]] for each axis."""
    a, b, c = dt**4 / 4.0, dt**3 / 2.0, dt**2
    return q * np.array([[a, 0, b, 0], [0, a, 0, b], [b, 0, c, 0], [0, b, 0, c]])


def polar_measurement_cov(r: float, az_rad: float, sigma_r: float, sigma_az_rad: float) -> np.ndarray:
    """R = J diag(sr^2, sa^2) J^T for x = r sin(az), y = r cos(az).

    J = [[sin az, r cos az], [cos az, -r sin az]], so cross-range sigma is r * sa.
    """
    s, c = math.sin(az_rad), math.cos(az_rad)
    J = np.array([[s, r * c], [c, -r * s]])
    return J @ np.diag([sigma_r**2, sigma_az_rad**2]) @ J.T


class KalmanCV:
    """Single-model constant-velocity Kalman filter."""

    def __init__(self, x: np.ndarray, P: np.ndarray, q: float):
        self.x = np.asarray(x, dtype=float).copy()
        self.P = np.asarray(P, dtype=float).copy()
        self.q = q

    def predict(self, dt: float) -> None:
        if dt <= 0:
            return
        F = cv_transition(dt)
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + cv_process_noise(dt, self.q)

    def innovation(self, z: np.ndarray, R: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """nu = z - H x, S = H P H^T + R."""
        return z - self.x[:2], self.P[:2, :2] + R

    def update(self, z: np.ndarray, R: np.ndarray) -> float:
        """Joseph-form update; returns the normalised innovation squared nu^T S^-1 nu."""
        nu, S = self.innovation(z, R)
        Sinv = np.linalg.inv(S)
        K = self.P @ H.T @ Sinv
        self.x = self.x + K @ nu
        A = I4 - K @ H
        self.P = A @ self.P @ A.T + K @ R @ K.T
        self.P = 0.5 * (self.P + self.P.T)
        return float(nu @ Sinv @ nu)

    def miss(self) -> None:
        """No measurement this scan: nothing to do for a single model."""

    @property
    def mode_probs(self) -> tuple[float, float, float]:
        return 1.0, 0.0, 0.0
