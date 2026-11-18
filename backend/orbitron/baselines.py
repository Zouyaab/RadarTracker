"""Baseline tracker for the benchmark: greedy nearest neighbour + alpha-beta filter + 3-of-5 logic.

This is the 'simple tracker' most first attempts use. Each track takes the closest unused plot
within a fixed 400 m gate (greedy, in track-ID order), then
  x = x_pred + alpha (z - x_pred),  v = v + (beta / dt) (z - x_pred)
with alpha = 0.5, beta = 0.2. It has no covariance, so gating cannot adapt to range or manoeuvres.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .tracking.tracker import Measurement


@dataclass
class ABTrack:
    id: int
    x: np.ndarray  # [x, y, vx, vy]
    status: str = "tentative"
    misses: int = 0
    klass: str = "unknown"
    icao: str | None = None
    hits: deque = field(default_factory=lambda: deque([True], maxlen=5))
    speed_hist: deque = field(default_factory=lambda: deque(maxlen=15))

    @property
    def is_confirmed(self) -> bool:
        return self.status in ("confirmed", "coasting")

    @property
    def P(self) -> np.ndarray:
        return np.diag([50.0**2, 50.0**2, 10.0**2, 10.0**2])

    @property
    def speed(self) -> float:
        return float(math.hypot(self.x[2], self.x[3]))

    @property
    def slow(self) -> bool:
        return len(self.speed_hist) >= 3 and self.speed < 4.5


class AlphaBetaNN:
    def __init__(self, gate_m: float = 400.0, alpha: float = 0.5, beta: float = 0.2, m: int = 3, n: int = 5, max_misses: int = 3):
        self.gate_m, self.alpha, self.beta = gate_m, alpha, beta
        self.m, self.n, self.max_misses = m, n, max_misses
        self.tracks: dict[int, ABTrack] = {}
        self.next_id = 1
        self.t: float | None = None
        self.deleted: list[int] = []

    def step(self, t: float, meas: list[Measurement]) -> dict[int, int]:
        dt = 0.0 if self.t is None else t - self.t
        self.t = t
        self.deleted = []
        used: set[int] = set()
        out: dict[int, int] = {}
        for tid in sorted(self.tracks):
            trk = self.tracks[tid]
            pred = trk.x[:2] + trk.x[2:] * dt
            best, best_d = -1, self.gate_m
            for j, m in enumerate(meas):
                if j in used:
                    continue
                d = math.hypot(m.x - pred[0], m.y - pred[1])
                if d < best_d:
                    best, best_d = j, d
            if best >= 0:
                used.add(best)
                z = meas[best].z
                r = z - pred
                pos = pred + self.alpha * r
                vel = trk.x[2:] + (self.beta / dt) * r if dt > 0 else trk.x[2:]
                trk.x = np.concatenate([pos, vel])
                trk.hits.append(True)
                trk.misses = 0
                out[meas[best].plot_id] = tid
                if trk.status == "coasting" or (trk.status == "tentative" and sum(trk.hits) >= self.m):
                    trk.status = "confirmed"
            else:
                trk.x = np.concatenate([pred, trk.x[2:]])
                trk.hits.append(False)
                trk.misses += 1
                if trk.is_confirmed:
                    trk.status = "coasting"
                    if trk.misses >= self.max_misses:
                        self._delete(tid)
                elif sum(trk.hits) + (self.n - len(trk.hits)) < self.m or len(trk.hits) >= self.n:
                    self._delete(tid)
            if tid in self.tracks:
                trk.speed_hist.append(trk.speed)
        for j, m in enumerate(meas):
            if j not in used:
                self.tracks[self.next_id] = ABTrack(self.next_id, np.array([m.x, m.y, 0.0, 0.0]))
                out[m.plot_id] = self.next_id
                self.next_id += 1
        return out

    def _delete(self, tid: int) -> None:
        self.tracks.pop(tid, None)
        self.deleted.append(tid)

    def alive_ids(self) -> set[int]:
        return set(self.tracks)
