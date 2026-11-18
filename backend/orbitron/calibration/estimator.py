"""ADS-B-aided radar bias calibration.

A misaligned radar reports range + b_r and azimuth + b_az for every target. Cooperative aircraft
broadcast where they really are (ADS-B), so for each radar plot of a linked aircraft the residual
    e_r = r_plot - r_adsb,   e_az = wrap(az_plot - az_adsb)
is an unbiased sample of (b_r, b_az) plus noise. We average these with a slow recursive filter
(b += k (e - b), k = max(1/n, 1/200)), reject outliers beyond 3 sigma of the current estimate
(5 sigma during the first 20 pairs), quarantine aircraft whose residuals keep failing (spoofed or
faulty ADS-B), and apply the correction only once 20 pairs have been accepted.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

MIN_PAIRS = 20
STREAK_NEEDED = 3
QUARANTINE_SCANS = 30


def wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


@dataclass
class _Axis:
    """Recursive mean and spread of one residual axis."""

    mean: float = 0.0
    m2: float = 0.0  # Welford sum of squared deviations
    n: int = 0

    def update(self, e: float, k_min: float) -> None:
        self.n += 1
        k = max(1.0 / self.n, k_min)
        d = e - self.mean
        self.mean += k * d
        self.m2 += d * (e - self.mean)

    @property
    def std(self) -> float:
        return math.sqrt(self.m2 / (self.n - 1)) if self.n > 1 else float("nan")

    def stderr(self, k_min: float) -> float:
        n_eff = min(self.n, int(1.0 / k_min))
        return self.std / math.sqrt(n_eff) if self.n > 1 else float("nan")


@dataclass
class BiasEstimator:
    enabled: bool = True
    k_min: float = 1.0 / 200.0
    range_axis: _Axis = field(default_factory=_Axis)
    az_axis: _Axis = field(default_factory=_Axis)
    rejected: int = 0
    streak: dict[str, int] = field(default_factory=dict)
    recent: dict[str, deque] = field(default_factory=dict)  # last 5 accept/reject per aircraft
    quarantine: dict[str, int] = field(default_factory=dict)  # icao -> scans left
    converged_at: float | None = None
    last_t: float = 0.0
    early: list[tuple[float, float]] | None = field(default_factory=list)  # first pairs, before the robust refit

    def _robust_refit(self, s_r: float, s_az: float) -> None:
        """At the 20th pair: restart the mean from the early pairs within 3 sigma of their median.

        The wide early pairing window (needed while the bias is unknown) can catch a clutter plot;
        this keeps one bad early pair from staying in the average forever.
        """
        med_r = sorted(e[0] for e in self.early)[len(self.early) // 2]
        med_az = sorted(e[1] for e in self.early)[len(self.early) // 2]
        keep = [e for e in self.early if abs(e[0] - med_r) <= 3 * s_r and abs(wrap_deg(e[1] - med_az)) <= 3 * s_az]
        self.rejected += len(self.early) - len(keep)
        self.range_axis, self.az_axis = _Axis(), _Axis()
        for e_r, e_az in keep:
            self.range_axis.update(e_r, self.k_min)
            self.az_axis.update(e_az, self.k_min)
        self.early = None

    @property
    def pairs(self) -> int:
        return self.range_axis.n

    @property
    def applied(self) -> bool:
        return self.enabled and self.pairs >= MIN_PAIRS

    @property
    def range_bias_m(self) -> float:
        return self.range_axis.mean

    @property
    def az_bias_deg(self) -> float:
        return self.az_axis.mean

    def converged(self) -> bool:
        se_r, se_a = self.range_axis.stderr(self.k_min), self.az_axis.stderr(self.k_min)
        return self.pairs >= MIN_PAIRS and se_r < 5.0 and se_a < 0.05

    def correct(self, r: float, az_deg: float) -> tuple[float, float]:
        """Remove the estimated bias from one plot (only once applied)."""
        if not self.applied:
            return r, az_deg
        return max(1.0, r - self.range_bias_m), (az_deg - self.az_bias_deg) % 360.0

    def pair_plots(
        self,
        adsb: list[tuple[str, float, float]],
        plots: list[tuple[float, float]],
        sigma_r: float,
        sigma_az_deg: float,
    ) -> list[tuple[str, float, float, float, float]]:
        """Pair each ADS-B position (icao, r, az) with the one raw radar plot (r, az) that can explain it.

        Independent of the tracker, because a biased radar pushes tracks outside the fusion gate.
        Before the estimate exists the window allows up to 300 m / 3 deg of bias; afterwards it is
        5 sigma around the current estimate. Ambiguous cases (two plots in the window) are skipped.
        """
        out = []
        early = self.pairs < MIN_PAIRS
        for icao, r_a, az_a in adsb:
            win_r = max(5 * sigma_r, 300.0) if early else 5 * sigma_r
            win_az = max(5 * sigma_az_deg, 3.0) if early else 5 * sigma_az_deg
            hits = []
            for r_p, az_p in plots:
                dr = r_p - r_a - self.range_bias_m
                daz = wrap_deg(az_p - az_a - self.az_bias_deg)
                if abs(dr) <= win_r and abs(daz) <= win_az:
                    hits.append(((dr / win_r) ** 2 + (daz / win_az) ** 2, r_p, az_p))
            if len(hits) == 1:
                _, r_p, az_p = hits[0]
                out.append((icao, r_p, az_p, r_a, az_a))
        return out

    def observe(
        self,
        t: float,
        samples: list[tuple[str, float, float, float, float]],
        sigma_r: float,
        sigma_az_deg: float,
        sigma_adsb: float,
    ) -> None:
        """samples: (icao, r_plot, az_plot_deg, r_adsb, az_adsb_deg) pairs found this scan."""
        self.last_t = t
        for icao in list(self.quarantine):
            self.quarantine[icao] -= 1
            if self.quarantine[icao] <= 0:
                del self.quarantine[icao]
        seen = set()
        for icao, r_p, az_p, r_a, az_a in samples:
            seen.add(icao)
            if icao in self.quarantine:
                continue
            e_r = r_p - r_a
            e_az = wrap_deg(az_p - az_a)
            s_r = math.hypot(sigma_r, sigma_adsb)
            s_az = math.hypot(sigma_az_deg, math.degrees(sigma_adsb / max(r_a, 1.0)))
            k = 5.0 if self.pairs < MIN_PAIRS else 3.0
            ok = abs(e_r - self.range_bias_m) <= k * s_r and abs(wrap_deg(e_az - self.az_bias_deg)) <= k * s_az
            hist = self.recent.setdefault(icao, deque(maxlen=5))
            hist.append(ok)
            if not ok:
                self.rejected += 1
                self.streak[icao] = 0
                if list(hist).count(False) >= 3:
                    self.quarantine[icao] = QUARANTINE_SCANS
                continue
            self.streak[icao] = self.streak.get(icao, 0) + 1
            if self.streak[icao] < STREAK_NEEDED:
                continue
            self.range_axis.update(e_r, self.k_min)
            self.az_axis.update(e_az, self.k_min)
            if self.early is not None:
                self.early.append((e_r, e_az))
                if len(self.early) >= MIN_PAIRS:
                    self._robust_refit(s_r, s_az)
        for icao in list(self.streak):
            if icao not in seen:
                self.streak[icao] = 0  # consecutive agreements only
        if self.converged_at is None and self.converged():
            self.converged_at = t

    def state(self, injected: tuple[float, float] | None) -> dict[str, Any]:
        def num(v: float, nd: int) -> float | None:
            return None if math.isnan(v) else round(v, nd)

        return {
            "enabled": self.enabled,
            "applied": self.applied,
            "pairs": self.pairs,
            "min_pairs": MIN_PAIRS,
            "range_bias_m": round(self.range_bias_m, 2),
            "az_bias_deg": round(self.az_bias_deg, 4),
            "range_stderr_m": num(self.range_axis.stderr(self.k_min), 2),
            "az_stderr_deg": num(self.az_axis.stderr(self.k_min), 4),
            "converged": self.converged(),
            "converged_at_s": self.converged_at,
            "rejected": self.rejected,
            "quarantined": sorted(self.quarantine),
            "injected": None if injected is None else {"range_bias_m": injected[0], "az_bias_deg": injected[1]},
        }
