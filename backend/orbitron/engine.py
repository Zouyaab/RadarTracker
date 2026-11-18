"""Engine: one radar scan in, one Frame out.

Pipeline per scan: simulator -> tracker (predict, gate, Hungarian, M-of-N) -> ADS-B fusion and
DARK labelling -> conflict monitor -> metrics against truth -> Frame (the data contract).
"""
from __future__ import annotations

import math
import time
from typing import Any

from . import features
from .calibration import BiasEstimator
from .explain import quality, track_explain
from .zones import AlertBook, Runway, ZoneMonitor, corridor_polygons
from .export import TrackLog
from .track_alerts import TrackEventMonitor
from .conflict import ConflictMonitor
from .contracts import (
    Adsb,
    Alert,
    Frame,
    Metrics,
    ModeProbs,
    Params,
    Plot,
    Track as TrackOut,
    TrackFlags,
    Truth,
    Zone,
)
from .fusion import AdsbFusion
from .metrics import MetricsEvaluator
from .sim import Simulator
from .tracking import Measurement, Tracker, TrackerConfig, polar_measurement_cov
from .tracking.imm import IMMFilter

LEVEL_RANK = {"warning": 0, "caution": 1, "advisory": 2}
LINK_GATE_SIGMA = math.sqrt(13.8155)  # ADS-B link attach gate, chi2.ppf(0.999, 2), in sigmas


def _r(v: float, nd: int = 1) -> float:
    return round(float(v), nd)


class Engine:
    def __init__(
        self,
        scenario: str = "normal",
        seed: int = 7,
        params: dict[str, Any] | None = None,
        tracker_config: TrackerConfig | None = None,
        debug: bool = True,
        loop: bool = True,
    ):
        self.tracker_config = tracker_config or TrackerConfig()
        self.debug = debug
        self.loop = loop
        self.reset(scenario, seed, params)

    def load_import(self, make_source) -> None:
        """Upgrade 5: run imported plots/ADS-B (no ground truth) through the same pipeline."""
        self._import_factory = make_source
        self.reset("imported", 0)

    def reset(self, scenario: str | None = None, seed: int | None = None, params: dict[str, Any] | None = None) -> None:
        scenario = scenario or getattr(self, "scenario", "normal")
        seed = int(seed if seed is not None else getattr(self, "seed", 7))
        if scenario == "imported" and getattr(self, "_import_factory", None) is not None:
            sim = self._import_factory()
        else:
            sim = Simulator(scenario, seed, params)  # raises KeyError/ValueError before touching state
        self.scenario, self.seed = scenario, seed
        self.user_params = dict(params or {})
        self.sim = sim
        self.tracker = Tracker(self.tracker_config)
        self.fusion = AdsbFusion()
        self.conflict = ConflictMonitor(seed=seed)
        self.metrics = MetricsEvaluator()
        self.last_frame: Frame | None = None
        self.event_log: list[dict[str, Any]] = []
        self.calibration = BiasEstimator(enabled=getattr(self, "calibration_enabled", True))  # upgrade 2
        self.runway: Runway = getattr(self, "runway", None) or Runway()  # upgrade 4 (kept across resets)
        self.zone_monitor = ZoneMonitor()
        self.alert_book = AlertBook()
        self.track_log = TrackLog()  # upgrade 5
        self.track_events = TrackEventMonitor()
        self._ended, self._lifetimes = [], {}

    def set_runway(self, **changes: Any) -> Runway:
        for k, v in changes.items():
            if v is not None:
                setattr(self.runway, k, float(v))
        return self.runway

    def corridors(self) -> list[dict[str, Any]]:
        return corridor_polygons(self.runway) if features.enabled("corridors") else []

    def set_calibration(self, enabled: bool, reset: bool = False) -> None:
        self.calibration_enabled = enabled
        if reset:
            self.calibration = BiasEstimator(enabled=enabled)
        self.calibration.enabled = enabled

    def set_params(self, **changes: Any) -> None:
        """Live parameter change: applies from the next scan, no restart."""
        changes = {k: v for k, v in changes.items() if v is not None}
        self.sim.set_params(**changes)
        self.user_params.update(changes)

    def step(self) -> Frame:
        if self.loop and self.sim.t >= self.sim.spec.duration_s:
            self.reset(self.scenario, self.seed, self.user_params)
        s = self.sim.step()
        p = self.sim.params
        sa = math.radians(p.az_sigma_deg)
        t0 = time.perf_counter()
        self.tracker.cfg.recovery = features.enabled("recovery")
        use_cal = features.enabled("calibration") and self.calibration.applied
        meas = []
        for pl in s.plots:
            if use_cal:  # upgrade 2: remove the estimated radar bias before tracking
                r, az = self.calibration.correct(pl.range, pl.az)
                a = math.radians(az)
                meas.append(Measurement(r * math.sin(a), r * math.cos(a), polar_measurement_cov(r, a, p.range_sigma, sa), pl.id))
            else:
                meas.append(Measurement(pl.x, pl.y, polar_measurement_cov(pl.range, math.radians(pl.az), p.range_sigma, sa), pl.id))
        self.tracker.step(s.t, meas)
        self.fusion.cfg.adsb_sigma = p.adsb_sigma
        self.fusion.coverage_m = p.max_range
        alerts = self.fusion.process(self.tracker, s.adsb, s.t, s.zones)
        if features.enabled("calibration"):
            self._observe_bias(s)
        alerts += self.conflict.process(self.tracker, s.t, s.scan)
        if features.enabled("track_alerts"):
            alerts += self.track_events.process(self.tracker, s.t, p.max_range, quality)
        if features.enabled("corridors"):
            alerts += self.zone_monitor.process(self.tracker.tracks.values(), self.corridors())
            alerts = self.alert_book.update(s.t, alerts)
        if features.enabled("import_export"):
            self.track_log.record(s.t, self.tracker.tracks.values())
        tracker_ms = (time.perf_counter() - t0) * 1000.0
        alerts.sort(key=lambda a: (LEVEL_RANK[a.level], a.tcpa_s if a.tcpa_s is not None else -1.0, a.id))
        for a in alerts:  # upgrade 3: every alert carries its reasoning (or none when the flag is off)
            if not features.enabled("explain"):
                a.explain = None
            elif a.explain is None:
                a.explain = {"reason": a.message}
        metrics = self.metrics.update(s.t, s.truth, s.plots, list(self.tracker.tracks.values()),
                                      self.tracker.alive_ids(), tracker_ms)
        self._log_alerts(s.t, alerts)
        frame = self._frame(s, alerts, metrics)
        self.last_frame = frame
        return frame

    def _observe_bias(self, s) -> None:
        """Pair ADS-B reports with raw radar plots and feed the residuals to the bias estimator."""
        latest = {}
        for m in s.adsb:
            if m.icao not in latest or m.t > latest[m.icao].t:
                latest[m.icao] = m
        flagged = {icao for icao, lk in self.fusion.links.items() if lk.mismatch}
        adsb = []
        for icao, m in latest.items():
            if icao in flagged:
                continue
            dt = s.t - m.t
            ax, ay = m.x + m.vx * dt, m.y + m.vy * dt
            adsb.append((icao, math.hypot(ax, ay), math.degrees(math.atan2(ax, ay)) % 360.0))
        p = self.sim.params
        samples = self.calibration.pair_plots(adsb, [(pl.range, pl.az) for pl in s.plots], p.range_sigma, p.az_sigma_deg)
        self.calibration.observe(s.t, samples, p.range_sigma, p.az_sigma_deg, p.adsb_sigma)

    def _log_alerts(self, t: float, alerts: list[Alert]) -> None:
        prev = {a["id"]: a["level"] for a in self.event_log[-50:]}
        for a in alerts:
            if prev.get(a.id) != a.level:
                self.event_log.append({"t": t, "id": a.id, "level": a.level, "kind": a.kind, "message": a.message})
        self.event_log = self.event_log[-200:]

    def _frame(self, s, alerts: list[Alert], metrics: Metrics) -> Frame:
        p = self.sim.params
        explain_on = features.enabled("explain")
        tracks_out = []
        for trk in self.tracker.tracks.values():
            P = trk.P
            mp = trk.filt.mode_probs
            turn = math.degrees(trk.filt.turn_rate) if isinstance(trk.filt, IMMFilter) and mp[1] > 0.5 else 0.0
            tracks_out.append(TrackOut(
                id=trk.id, status=trk.status, klass=trk.klass, icao=trk.icao,
                x=_r(trk.x[0]), y=_r(trk.x[1]), vx=_r(trk.x[2], 2), vy=_r(trk.x[3], 2),
                speed=_r(trk.speed), heading=_r(trk.heading), turn_rate_dps=_r(turn, 2),
                pos_cov=[[_r(P[0, 0]), _r(P[0, 1])], [_r(P[1, 0]), _r(P[1, 1])]],
                mode_probs=ModeProbs(cv=_r(mp[0], 3), ct=_r(mp[1], 3), mnv=_r(mp[2], 3)),
                age=_r(s.t - trk.born_t),
                history=[[_r(x), _r(y)] for x, y in trk.history],
                predicted=[[_r(x), _r(y)] for x, y in trk.predicted_path(60.0, 5.0)] if trk.is_confirmed else [],
                flags=TrackFlags(adsb_mismatch=trk.adsb_mismatch, restricted_zone=trk.restricted_zone),
                quality=quality(trk, s.t) if explain_on else None,
                explain=(track_explain(trk, self.tracker.cfg, getattr(self.fusion, "last_healthy", False),
                                       self.fusion.cfg.dark_after_s, LINK_GATE_SIGMA) if explain_on else None),
            ))
        return Frame(
            t=s.t, scan=s.scan, scenario=self.scenario, seed=self.seed,
            params=Params(range_sigma=p.range_sigma, az_sigma_deg=p.az_sigma_deg, pd=p.pd, clutter_rate=p.clutter_rate,
                          adsb_enabled=p.adsb_enabled, adsb_spoof=p.adsb_spoof, adsb_dropout=p.adsb_dropout,
                          scan_period=p.scan_period, max_range=p.max_range,
                          range_bias=p.range_bias, az_bias_deg=p.az_bias_deg),
            plots=[Plot(id=pl.id, x=_r(pl.x), y=_r(pl.y), range=_r(pl.range), az=_r(pl.az, 3),
                        kind=pl.kind if self.debug else None) for pl in s.plots],
            adsb=[Adsb(icao=m.icao, x=_r(m.x), y=_r(m.y), vx=_r(m.vx, 2), vy=_r(m.vy, 2))
                  for m in {m.icao: m for m in sorted(s.adsb, key=lambda m: m.t)}.values()],
            tracks=tracks_out,
            truth=[Truth(id=tr.id, kind=tr.kind, x=_r(tr.x), y=_r(tr.y), vx=_r(tr.vx, 2), vy=_r(tr.vy, 2),
                         cooperative=tr.cooperative) for tr in s.truth],
            alerts=alerts,
            zones=[Zone(id=z.id, type=z.type, polygon=z.polygon) for z in s.zones]
            + [Zone(**z) for z in self.corridors()],
            metrics=metrics,
            calibration=(self.calibration.state((p.range_bias, p.az_bias_deg))
                         if features.enabled("calibration") else None),
            data_source=getattr(self.sim, "data_source", "simulated"),
            consistency=self._consistency() if getattr(self.sim, "data_source", "simulated") != "simulated" else None,
        )

    def _consistency(self) -> dict[str, Any]:
        """Truth-free health metrics for imported data: innovation consistency, lifetime, fragmentation."""
        conf = [t for t in self.tracker.tracks.values() if t.is_confirmed]
        nis = [v for t in conf for v in t.nis_hist]
        self._ended = getattr(self, "_ended", [])
        for tid in self.tracker.deleted:
            life = self._lifetimes.pop(tid, None) if hasattr(self, "_lifetimes") else None
            if life is not None:
                self._ended.append(life)
        self._lifetimes = {t.id: self.sim.t - t.born_t for t in conf}
        lives = self._ended + list(self._lifetimes.values())
        return {
            "mean_nis": round(sum(nis) / len(nis), 2) if nis else None,
            "nis_expected": 2.0,
            "confirmed_tracks": len(conf),
            "mean_track_lifetime_s": round(sum(lives) / len(lives), 1) if lives else None,
            "fragmented_tracks": len(self._ended),
        }
