"""Primary radar + ADS-B simulator with known ground truth.

Radar: each target in coverage is detected with probability Pd * pd_scale. A detection is
range r + N(0, sr^2) and azimuth az + N(0, sa^2) (clockwise from north), so
x = r sin(az), y = r cos(az). Clutter count ~ Poisson(rate), uniform over the coverage disc.
ADS-B: cooperative targets only, 1 Hz, position + N(0, sigma^2 I), optional dropout and spoof.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .params import SimParams
from .scenarios import ScenarioSpec, SpoofSpec, Target, ZoneSpec, build_scenario

SUBSTEP_S = 0.1


@dataclass
class RadarPlot:
    id: int
    x: float
    y: float
    range: float
    az: float  # degrees clockwise from north
    kind: str  # target or clutter
    truth_id: int  # -1 for clutter


@dataclass
class AdsbMsg:
    icao: str
    t: float
    x: float
    y: float
    vx: float
    vy: float
    truth_id: int


@dataclass
class TruthSnap:
    id: int
    kind: str
    x: float
    y: float
    vx: float
    vy: float
    cooperative: bool
    icao: str | None
    in_coverage: bool


@dataclass
class SimStep:
    t: float
    scan: int
    truth: list[TruthSnap]
    plots: list[RadarPlot]
    adsb: list[AdsbMsg]
    zones: list[ZoneSpec]


class Simulator:
    """Deterministic simulator: the same (scenario, seed, params) always gives the same output."""

    def __init__(self, scenario: str = "normal", seed: int = 7, params: dict[str, Any] | SimParams | None = None):
        self.spec: ScenarioSpec = build_scenario(scenario)
        self.seed = int(seed)
        base = SimParams().updated(**self.spec.params)
        if isinstance(params, SimParams):
            base = params
        elif params:
            base = base.updated(**params)
        self.params = base
        streams = np.random.SeedSequence(self.seed).spawn(4)
        self.rng_motion, self.rng_radar, self.rng_clutter, self.rng_adsb = (np.random.default_rng(s) for s in streams)
        self.targets: list[Target] = self.spec.targets
        self.t = 0.0
        self.scan = 0
        self._next_plot_id = 1

    @property
    def scenario(self) -> str:
        return self.spec.name

    def set_params(self, **changes: Any) -> None:
        was_spoofing = self.params.adsb_spoof
        self.params = self.params.updated(**changes)
        # Spoof toggled on in a scenario without a scripted spoof: drift the first cooperative
        # aircraft's ADS-B from now on (used by the calibration outlier-rejection test button).
        if self.params.adsb_spoof and not was_spoofing and (self.spec.spoof is None or self.spec.spoof.t_start > self.t):
            coop = next((tg for tg in self.targets if tg.cooperative and tg.icao), None)
            if coop is not None and self.spec.spoof is None:
                self.spec.spoof = SpoofSpec(truth_id=coop.id, t_start=self.t)

    def step(self) -> SimStep:
        """Advance one scan period (except on the first call) and return that scan's data."""
        adsb: list[AdsbMsg] = []
        if self.scan > 0:
            n = int(round(self.params.scan_period / SUBSTEP_S))
            for _ in range(n):
                self._integrate(SUBSTEP_S)
                self.t = round(self.t + SUBSTEP_S, 6)
                if abs(self.t - round(self.t)) < 1e-6:
                    adsb.extend(self._adsb_reports())
        else:
            adsb.extend(self._adsb_reports())
        plots = self._radar_scan()
        step = SimStep(self.t, self.scan, self._truth(), plots, adsb, list(self.spec.zones))
        self.scan += 1
        return step

    def _integrate(self, dt: float) -> None:
        for tgt in self.targets:
            if tgt.active(self.t):
                tgt.state = tgt.model.step(tgt.state, dt, self.rng_motion)

    def _in_coverage(self, tgt: Target) -> bool:
        r = math.hypot(tgt.state[0], tgt.state[1])
        return tgt.active(self.t) and self.params.min_range <= r <= self.params.max_range

    def _truth(self) -> list[TruthSnap]:
        return [
            TruthSnap(t.id, t.kind, float(t.state[0]), float(t.state[1]), float(t.state[2]), float(t.state[3]),
                      t.cooperative, t.icao, self._in_coverage(t))
            for t in self.targets
            if t.active(self.t)
        ]

    def _radar_scan(self) -> list[RadarPlot]:
        p = self.params
        rng = self.rng_radar
        sa = math.radians(p.az_sigma_deg)
        raw: list[tuple[float, float, str, int]] = []
        for tgt in self.targets:
            # Draw the random numbers for every target so a Pd change does not reshuffle the noise.
            u, n_r, n_a = rng.random(), rng.normal(), rng.normal()
            if not self._in_coverage(tgt) or u > p.pd * tgt.pd_scale:
                continue
            r = math.hypot(tgt.state[0], tgt.state[1])
            az = math.atan2(tgt.state[0], tgt.state[1])
            rm = max(1.0, r + p.range_bias + p.range_sigma * n_r)
            am = az + math.radians(p.az_bias_deg) + sa * n_a
            raw.append((rm, am, "target", tgt.id))
        crng = self.rng_clutter
        n_clutter = int(crng.poisson(p.clutter_rate))
        for _ in range(n_clutter):
            r = p.max_range * math.sqrt(crng.uniform((p.min_range / p.max_range) ** 2, 1.0))
            raw.append((r, crng.uniform(0.0, 2 * math.pi), "clutter", -1))
        order = rng.permutation(len(raw)) if raw else []
        plots = []
        for i in order:
            rm, am, kind, tid = raw[i]
            plots.append(
                RadarPlot(self._next_plot_id, rm * math.sin(am), rm * math.cos(am), rm,
                          math.degrees(am) % 360.0, kind, tid)
            )
            self._next_plot_id += 1
        return plots

    def _adsb_reports(self) -> list[AdsbMsg]:
        p = self.params
        rng = self.rng_adsb
        out: list[AdsbMsg] = []
        spoof = self.spec.spoof if p.adsb_spoof else None
        for tgt in self.targets:
            if not (tgt.cooperative and tgt.icao and tgt.active(self.t)):
                continue
            drop, noise = rng.random(), rng.normal(size=2)
            if not p.adsb_enabled or drop < p.adsb_dropout:
                continue
            x, y, vx, vy = (float(v) for v in tgt.state)
            if math.hypot(x, y) > p.max_range * 1.3:
                continue
            if spoof is not None and spoof.truth_id == tgt.id and self.t >= spoof.t_start:
                d = min(spoof.rate_mps * (self.t - spoof.t_start), spoof.max_offset_m)
                h = math.radians(spoof.direction_deg)
                x += d * math.sin(h)
                y += d * math.cos(h)
                if d < spoof.max_offset_m:
                    vx += spoof.rate_mps * math.sin(h)
                    vy += spoof.rate_mps * math.cos(h)
            out.append(AdsbMsg(tgt.icao, self.t, x + p.adsb_sigma * noise[0], y + p.adsb_sigma * noise[1], vx, vy, tgt.id))
        return out
