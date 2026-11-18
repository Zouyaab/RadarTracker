"""Multi-target track manager.

Each scan: predict every track to the scan time, associate in two stages (confirmed/coasting
tracks first, then tentative tracks get the leftovers), start a tentative track on every plot
still unused, then apply M-of-N confirmation and miss-based deletion.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree
from scipy.stats import chi2

from .association import gnn_assign, mahalanobis_matrix
from .imm import IMMFilter
from .kalman import KalmanCV, cv_transition


@dataclass
class TrackerConfig:
    """All tracker tuning in one place. q values are acceleration variances (m^2/s^4)."""

    q: float = 2.25  # single-model CV, sigma_a = 1.5 m/s^2
    use_imm: bool = True
    imm_q_cv: float = 0.1  # IMM straight-flight model, sigma_a ~ 0.3 m/s^2
    imm_q_ct: float = 0.5  # IMM coordinated-turn model, sigma_a ~ 0.7 m/s^2
    imm_q_w: float = 4e-4  # turn-rate random walk, (rad/s)^2 per s
    imm_q_mnv: float = 4.0  # IMM erratic-manoeuvre model, sigma_a = 2 m/s^2
    gate_prob: float = 0.99
    # 4-of-6 confirmation (not 3-of-5): the Monte Carlo benchmark showed 3-of-5 confirms clutter
    # chains under heavy noise (4.9 false tracks per 100 scans in 'stress' vs 0.3 with 4-of-6),
    # at the cost of one extra scan (2 s) before a new track is confirmed.
    m: int = 4
    n: int = 6
    max_misses: int = 3
    init_velocity_sigma: float = 50.0
    history_len: int = 30
    pregate: bool = True  # upgrade 6: KD-tree pre-gating (identical results, faster at scale)
    max_speed: float = 120.0  # m/s; faster tracks are physically implausible here (clutter chains)
    slow_window: int = 5
    clutter_window: int = 10
    clutter_speed: float = 4.0
    clutter_heading_var: float = 0.5

    @property
    def gate(self) -> float:
        """Squared Mahalanobis gate, chi2.ppf(p, 2) (9.21 for p = 0.99)."""
        return float(chi2.ppf(self.gate_prob, 2))


@dataclass
class Measurement:
    x: float
    y: float
    R: np.ndarray
    plot_id: int

    @property
    def z(self) -> np.ndarray:
        return np.array([self.x, self.y])


@dataclass
class Track:
    id: int
    filt: KalmanCV | IMMFilter
    born_t: float
    n_window: int
    history_len: int
    status: str = "tentative"  # tentative, confirmed, coasting
    misses: int = 0
    confirmed_t: float | None = None
    last_hit_t: float = 0.0
    klass: str = "unknown"
    icao: str | None = None
    adsb_mismatch: bool = False
    restricted_zone: bool = False
    clutter_suspect: bool = False
    last_nis: float | None = None
    last_z: np.ndarray | None = None  # raw radar plot used this scan (None on a miss)
    last_R: np.ndarray | None = None
    last_plot_id: int | None = None  # id of that plot (upgrades 2 and 3)
    last_d2: float | None = None  # its squared Mahalanobis distance at association
    candidates: list = field(default_factory=list)  # upgrade 3: [(plot_id, d2)] three cheapest plots
    gate_center: np.ndarray | None = None  # predicted position the gate was centred on
    gate_cov: np.ndarray | None = None  # innovation covariance S = P_pred + R
    adsb_sigma: float | None = None  # distance to the nearest ADS-B report in sigmas (set by fusion)
    adsb_near: str | None = None
    silent_s: float = 0.0  # seconds without an ADS-B match since confirmation (set by fusion)
    hit10: deque = field(init=False)
    nis_hist: deque = field(init=False)
    hits: deque = field(init=False)
    history: deque = field(init=False)
    speed_hist: deque = field(init=False)
    heading_hist: deque = field(init=False)

    def __post_init__(self) -> None:
        self.hits = deque([True], maxlen=self.n_window)
        self.history = deque(maxlen=self.history_len)
        self.speed_hist = deque(maxlen=15)
        self.heading_hist = deque(maxlen=15)
        self.hit10 = deque([True], maxlen=10)
        self.nis_hist = deque(maxlen=10)
        self.last_hit_t = self.born_t
        self.history.append((float(self.filt.x[0]), float(self.filt.x[1])))

    @property
    def x(self) -> np.ndarray:
        return self.filt.x

    @property
    def P(self) -> np.ndarray:
        return self.filt.P

    @property
    def speed(self) -> float:
        return float(math.hypot(self.x[2], self.x[3]))

    @property
    def heading(self) -> float:
        return float(math.degrees(math.atan2(self.x[2], self.x[3])) % 360.0)

    @property
    def is_confirmed(self) -> bool:
        return self.status in ("confirmed", "coasting")

    @property
    def slow(self) -> bool:
        """Slow mover (bird flock, wind turbine, hovering object): current or median recent speed under 4.5 m/s.

        Median and current speed are both used because the first velocity estimates of a new track are noisy.
        """
        if len(self.speed_hist) < 3:
            return False
        return min(self.speed, float(np.median(list(self.speed_hist)[-5:]))) < 4.5

    def predicted_path(self, horizon_s: float = 60.0, step_s: float = 5.0) -> list[tuple[float, float]]:
        """Future positions every step_s up to horizon_s (a turning IMM track follows its arc)."""
        times = [k * step_s for k in range(1, int(horizon_s / step_s + 1e-9) + 1)]
        if isinstance(self.filt, IMMFilter):
            return self.filt.predict_points(times)
        return [(float(p[0]), float(p[1])) for p in (cv_transition(t) @ self.x for t in times)]


class Tracker:
    def __init__(self, config: TrackerConfig | None = None):
        self.cfg = config or TrackerConfig()
        self.tracks: dict[int, Track] = {}
        self.next_id = 1
        self.t: float | None = None
        self.deleted: list[int] = []

    def _new_filter(self, m: Measurement) -> KalmanCV | IMMFilter:
        x = np.array([m.x, m.y, 0.0, 0.0])
        P = np.zeros((4, 4))
        P[:2, :2] = m.R
        P[2, 2] = P[3, 3] = self.cfg.init_velocity_sigma**2
        if self.cfg.use_imm:
            return IMMFilter(x, P, self.cfg.imm_q_cv, self.cfg.imm_q_ct, self.cfg.imm_q_w, self.cfg.imm_q_mnv)
        return KalmanCV(x, P, self.cfg.q)

    def _associate(self, tids: list[int], meas: list[Measurement], free: list[int]) -> tuple[dict[int, int], list[int]]:
        """Assign free measurement indices to the given tracks; returns ({track_id: meas_idx}, still_free)."""
        if not tids or not free:
            return {}, free
        pos = np.array([self.tracks[t].x[:2] for t in tids])
        cov = np.array([self.tracks[t].P[:2, :2] for t in tids])
        z = np.array([meas[i].z for i in free])
        R = np.array([meas[i].R for i in free])
        if self.cfg.pregate and len(tids) * len(free) > 400:
            d2 = self._pregated_d2(pos, cov, z, R)
        else:
            d2 = mahalanobis_matrix(pos, cov, z, R)
        # Upgrade 3 (explain): keep the predicted gate and the three cheapest candidate plots per track.
        for row, tid in enumerate(tids):
            trk = self.tracks[tid]
            order = np.argsort(d2[row])[:3]
            trk.candidates = [(meas[free[c]].plot_id, float(d2[row, c])) for c in order]
            trk.gate_center = pos[row].copy()
            trk.gate_cov = cov[row] + R[order[0]] if len(order) else None
        pairs, _, free_cols = gnn_assign(d2, self.cfg.gate)
        return {tids[r]: free[c] for r, c in pairs}, [free[c] for c in free_cols]

    def _pregated_d2(self, pos: np.ndarray, cov: np.ndarray, z: np.ndarray, R: np.ndarray) -> np.ndarray:
        """Upgrade 6: spatial pre-gating with a KD-tree before the Mahalanobis cost matrix.

        d2 = nu^T S^-1 nu >= |nu|^2 / lambda_max(S) and lambda_max(S) <= lambda_max(P) + lambda_max(R), so a plot
        farther than sqrt(gate * (lambda_max(P) + max lambda_max(R))) can never pass the gate. Those pairs get
        an infinite cost, which the assignment treats exactly like a gated-out pair: results are identical.
        """
        lam_p = np.linalg.eigvalsh(cov)[:, -1]
        lam_r = float(np.linalg.eigvalsh(R)[:, -1].max())
        radius = np.sqrt(self.cfg.gate * (lam_p + lam_r)) * 1.0001
        tree = cKDTree(z)
        d2 = np.full((len(pos), len(z)), np.inf)
        for row, (p, rad) in enumerate(zip(pos, radius)):
            cols = tree.query_ball_point(p, rad)
            if cols:
                cols = np.asarray(cols)
                d2[row, cols] = mahalanobis_matrix(p[None, :], cov[row][None], z[cols], R[cols])[0]
        return d2

    def step(self, t: float, meas: list[Measurement]) -> dict[int, int]:
        """Run one scan. Returns {plot_id: track_id} for every plot that updated or started a track."""
        dt = 0.0 if self.t is None else t - self.t
        self.t = t
        self.deleted = []
        for trk in self.tracks.values():
            trk.filt.predict(dt)

        free = list(range(len(meas)))
        mature = [tid for tid, tr in self.tracks.items() if tr.is_confirmed]
        young = [tid for tid, tr in self.tracks.items() if not tr.is_confirmed]
        assigned, free = self._associate(mature, meas, free)
        assigned_young, free = self._associate(young, meas, free)
        assigned.update(assigned_young)

        plot_to_track: dict[int, int] = {}
        for tid, trk in list(self.tracks.items()):
            if tid in assigned:
                m = meas[assigned[tid]]
                trk.last_z, trk.last_R, trk.last_plot_id = m.z, m.R, m.plot_id
                nu, S = trk.filt.innovation(m.z, m.R)
                trk.last_d2 = float(nu @ np.linalg.solve(S, nu))
                trk.nis_hist.append(trk.last_d2)
                trk.hit10.append(True)
                trk.last_nis = trk.filt.update(m.z, m.R)
                trk.hits.append(True)
                trk.misses = 0
                trk.last_hit_t = t
                plot_to_track[m.plot_id] = tid
                if trk.status == "coasting":
                    trk.status = "confirmed"
                elif trk.status == "tentative" and sum(trk.hits) >= self.cfg.m:
                    trk.status = "confirmed"
                    trk.confirmed_t = t
            else:
                trk.last_z = trk.last_R = None
                trk.last_plot_id = trk.last_d2 = None
                trk.hit10.append(False)
                trk.filt.miss()
                trk.hits.append(False)
                trk.misses += 1
                if trk.is_confirmed:
                    trk.status = "coasting"
                    if trk.misses >= self.cfg.max_misses:
                        self._delete(tid)
                        continue
                else:
                    remaining = self.cfg.n - len(trk.hits)
                    if sum(trk.hits) + remaining < self.cfg.m or len(trk.hits) >= self.cfg.n:
                        self._delete(tid)
                        continue
            if len(trk.hits) >= 3 and trk.speed > self.cfg.max_speed:
                self._delete(tid)  # velocity estimate settled and implausible: a chain of clutter
                continue
            trk.history.append((float(trk.x[0]), float(trk.x[1])))
            self._update_clutter_stats(trk)

        for i in free:
            m = meas[i]
            tid = self.next_id
            self.next_id += 1
            self.tracks[tid] = Track(tid, self._new_filter(m), t, self.cfg.n, self.cfg.history_len)
            plot_to_track[m.plot_id] = tid
        return plot_to_track

    def _delete(self, tid: int) -> None:
        self.tracks.pop(tid, None)
        self.deleted.append(tid)

    def _update_clutter_stats(self, trk: Track) -> None:
        """Clutter suspect: slow (< 4 m/s mean) and wandering (circular heading variance > 0.5) over 10 scans."""
        trk.speed_hist.append(trk.speed)
        trk.heading_hist.append(math.atan2(trk.x[2], trk.x[3]))
        w = self.cfg.clutter_window
        if len(trk.speed_hist) < w:
            trk.clutter_suspect = False
            return
        mean_speed = float(np.mean(list(trk.speed_hist)[-w:]))
        h = np.array(list(trk.heading_hist)[-w:])
        circ_var = 1.0 - math.hypot(float(np.mean(np.sin(h))), float(np.mean(np.cos(h))))
        trk.clutter_suspect = mean_speed < self.cfg.clutter_speed and circ_var > self.cfg.clutter_heading_var

    def confirmed(self) -> list[Track]:
        return [tr for tr in self.tracks.values() if tr.is_confirmed]

    def alive_ids(self) -> set[int]:
        return set(self.tracks)
