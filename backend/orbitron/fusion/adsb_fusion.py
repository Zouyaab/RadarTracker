"""ADS-B to radar-track fusion, DARK-target labelling, spoof detection and restricted zones.

Association: each ADS-B report is propagated to the scan time, then matched to confirmed radar
tracks by squared Mahalanobis distance d2 = nu^T (P_pos + R_adsb)^-1 nu with Hungarian matching.
Hysteresis: a link forms after 2 consecutive agreeing scans and is dropped after 10 s with no report.
Consistency is checked against the raw radar plot (not the fused state, which a slow spoof could
drag): d2 = (z_adsb - z_radar)^T (R_adsb + R_radar)^-1 (z_adsb - z_radar). The sum of the last 3
d2 values is chi-square with 6 degrees of freedom; above chi2.ppf(1 - 1e-4, 6) = 27.9 the link is
flagged adsb_mismatch (possible spoofing or faulty avionics) and is no longer fused.
An ADS-B report inside coverage with no radar track near it for 3 scans is flagged as a ghost.
Agreeing reports are fused as an extra sequential Kalman update with R = sigma_adsb^2 I.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import chi2

from ..contracts import Alert
from ..geometry import point_in_polygon
from ..sim.simulator import AdsbMsg
from ..tracking.association import gnn_assign, mahalanobis_matrix  # noqa: F401  (also used for explain)
from ..tracking.tracker import Track, Tracker


@dataclass
class FusionConfig:
    adsb_sigma: float = 10.0
    attach_scans: int = 2
    mismatch_d2: float = 16.0  # 4 sigma
    mismatch_scans: int = 3
    link_timeout_s: float = 10.0
    dark_after_s: float = 10.0
    feed_healthy_s: float = 5.0
    gate_prob: float = 0.999


@dataclass
class Link:
    icao: str
    track_id: int
    last_report_t: float
    disagree: int = 0
    mismatch: bool = False
    d2_window: deque = field(default_factory=lambda: deque(maxlen=3))


@dataclass
class AdsbFusion:
    cfg: FusionConfig = field(default_factory=FusionConfig)
    links: dict[str, Link] = field(default_factory=dict)
    candidates: dict[tuple[str, int], int] = field(default_factory=dict)
    last_feed_t: float | None = None
    last_match_t: dict[int, float] = field(default_factory=dict)
    zone_inside: dict[tuple[int, str], int] = field(default_factory=dict)
    ghost_scans: dict[str, int] = field(default_factory=dict)
    coverage_m: float = 15000.0
    mismatch_on: float = float(chi2.ppf(1 - 1e-4, 6))  # 27.9: false-alarm rate 1e-4 per scan
    mismatch_off: float = float(chi2.ppf(0.99, 6))  # 16.8: clear only once clearly consistent again
    trust_on_miss: float = float(chi2.ppf(0.9, 6))  # 10.6: fuse on radar-miss scans only below this
    fuse_gate: float = float(chi2.ppf(0.99, 2))  # 9.21: per-scan agreement needed to fuse

    def feed_healthy(self, t: float) -> bool:
        return self.last_feed_t is not None and t - self.last_feed_t <= self.cfg.feed_healthy_s

    def process(self, tracker: Tracker, reports: list[AdsbMsg], t: float, zones: list) -> list[Alert]:
        latest: dict[str, AdsbMsg] = {}
        for m in reports:
            if m.icao not in latest or m.t > latest[m.icao].t:
                latest[m.icao] = m
        if latest:
            self.last_feed_t = max(m.t for m in latest.values())

        tracks = tracker.tracks
        # Drop links whose track died or whose aircraft went silent.
        for icao, link in list(self.links.items()):
            if link.track_id not in tracks or t - link.last_report_t > self.cfg.link_timeout_s:
                del self.links[icao]

        R = np.eye(2) * self.cfg.adsb_sigma**2

        def predicted(m: AdsbMsg) -> tuple[np.ndarray, np.ndarray]:
            dt = t - m.t
            z = np.array([m.x + m.vx * dt, m.y + m.vy * dt])
            return z, R + np.eye(2) * (5.0 * dt) ** 2

        # 1. Existing links: check agreement against the raw radar plot (independent of the fused
        #    state, so a slowly drifting spoof cannot drag the track with it), then fuse or flag.
        for icao, link in self.links.items():
            m = latest.get(icao)
            if m is None:
                continue
            link.last_report_t = m.t
            trk = tracks[link.track_id]
            z, Rz = predicted(m)
            if trk.last_z is not None:
                nu, S = z - trk.last_z, trk.last_R + Rz
            else:
                nu, S = trk.filt.innovation(z, Rz)
            d2 = float(nu @ np.linalg.solve(S, nu))
            link.d2_window.append(d2)
            # Windowed test: sum of the last 3 d2 values is chi-square with 6 degrees of freedom.
            if len(link.d2_window) == link.d2_window.maxlen:
                total = sum(link.d2_window)
                if total > self.mismatch_on:
                    link.mismatch = True
                elif total < self.mismatch_off:
                    link.mismatch = False
            # On a radar miss there is no independent plot to check against, so bridge the gap with
            # ADS-B only when the recent window is clearly consistent (protects against slow spoofs).
            full = len(link.d2_window) == link.d2_window.maxlen
            window_ok = not full or sum(link.d2_window) <= self.mismatch_off
            trusted = trk.last_z is not None or (full and sum(link.d2_window) < self.trust_on_miss)
            # Fusion is stricter than the alarm: a half-drifted spoof must not pull the track.
            if d2 <= self.fuse_gate and window_ok and not link.mismatch and trusted:
                link.disagree = 0
                trk.filt.update(z, Rz)
                self.last_match_t[trk.id] = t
            else:
                link.disagree += 1

        # 2. New links between unlinked reports and unlinked confirmed tracks.
        linked_tracks = {lk.track_id for lk in self.links.values()}
        free_reports = [m for icao, m in latest.items() if icao not in self.links]
        free_tracks = [tr for tr in tracks.values() if tr.is_confirmed and tr.id not in linked_tracks]
        seen_pairs: set[tuple[str, int]] = set()
        if free_reports and free_tracks:
            zs = [predicted(m) for m in free_reports]
            d2 = mahalanobis_matrix(
                np.array([tr.x[:2] for tr in free_tracks]),
                np.array([tr.P[:2, :2] for tr in free_tracks]),
                np.array([z for z, _ in zs]),
                np.array([r for _, r in zs]),
            )
            pairs, _, _ = gnn_assign(d2, float(chi2.ppf(self.cfg.gate_prob, 2)))
            for r, c in pairs:
                key = (free_reports[c].icao, free_tracks[r].id)
                seen_pairs.add(key)
                self.candidates[key] = self.candidates.get(key, 0) + 1
                if self.candidates[key] >= self.cfg.attach_scans:
                    m, trk = free_reports[c], free_tracks[r]
                    self.links[m.icao] = Link(m.icao, trk.id, m.t)
                    z, Rz = zs[c]
                    trk.filt.update(z, Rz)
                    self.last_match_t[trk.id] = t
        self.candidates = {k: v for k, v in self.candidates.items() if k in seen_pairs and k[0] not in self.links}

        # 3. Classify every track and raise ADS-B / zone alerts.
        by_track = {lk.track_id: lk for lk in self.links.values()}
        healthy = self.feed_healthy(t)
        self.last_healthy = healthy
        alerts: list[Alert] = []
        # Upgrade 3 (explain): distance to the nearest ADS-B report, in sigmas of S = P_pos + R_adsb (vectorised).
        tlist = list(tracks.values())
        rep = [(icao, *predicted(m)) for icao, m in latest.items()]
        if tlist and rep:
            d2 = mahalanobis_matrix(np.array([tr.x[:2] for tr in tlist]), np.array([tr.P[:2, :2] for tr in tlist]),
                                    np.array([r[1] for r in rep]), np.array([r[2] for r in rep]))
            best = np.argmin(d2, axis=1)
        for k, trk in enumerate(tlist):
            if tlist and rep:
                trk.adsb_sigma, trk.adsb_near = float(np.sqrt(max(d2[k, best[k]], 0.0))), rep[best[k]][0]
            else:
                trk.adsb_sigma, trk.adsb_near = None, None
        for trk in tlist:
            trk.silent_s = t - max(trk.confirmed_t or t, self.last_match_t.get(trk.id, -1e9))
            link = by_track.get(trk.id)
            trk.icao = link.icao if link else None
            trk.adsb_mismatch = bool(link and link.mismatch)
            if not trk.is_confirmed:
                trk.klass = "unknown"
            elif link is not None:
                trk.klass = "cooperative"
            elif trk.clutter_suspect:
                trk.klass = "clutter_suspect"
            elif trk.slow:
                trk.klass = "unknown"  # slow mover: wait for the clutter classifier before calling it DARK
            elif healthy and t - max(trk.confirmed_t or t, self.last_match_t.get(trk.id, -1e9)) >= self.cfg.dark_after_s:
                trk.klass = "dark"
            elif trk.klass != "dark" or not healthy:
                trk.klass = "unknown"
            if trk.adsb_mismatch:
                m = latest.get(trk.icao or "")
                alerts.append(Alert(
                    id=f"M-{trk.icao}", level="caution", kind="adsb_mismatch", a=trk.id,
                    x=float(trk.x[0]), y=float(trk.x[1]),
                    message=f"T{trk.id} {trk.icao}: ADS-B position disagrees with radar"
                            + (f" by {np.hypot(m.x - trk.x[0], m.y - trk.x[1]):.0f} m" if m else "")
                            + " (possible spoofing or faulty avionics)",
                ))
            alerts.extend(self._zone_alerts(trk, zones))
        alerts.extend(self._ghost_alerts(tracker, latest, t, predicted))
        return alerts

    def _ghost_alerts(self, tracker: Tracker, latest: dict[str, AdsbMsg], t: float, predicted) -> list[Alert]:
        """ADS-B claims a position inside radar coverage where no radar track exists (3 scans running)."""
        out: list[Alert] = []
        tracks = list(tracker.tracks.values())
        for icao, m in latest.items():
            z, Rz = predicted(m)
            r = float(np.hypot(*z))
            if r > 0.95 * self.coverage_m or r < 400.0:
                self.ghost_scans.pop(icao, None)
                continue
            near = False
            if tracks:
                d2 = mahalanobis_matrix(np.array([tr.x[:2] for tr in tracks]), np.array([tr.P[:2, :2] for tr in tracks]),
                                        z[None, :], Rz[None, :, :])[:, 0]
                near = bool(np.any(d2 <= self.cfg.mismatch_d2 * 4))
            self.ghost_scans[icao] = 0 if near else self.ghost_scans.get(icao, 0) + 1
            if self.ghost_scans[icao] >= self.cfg.mismatch_scans:
                out.append(Alert(
                    id=f"G-{icao}", level="caution", kind="adsb_mismatch", x=float(z[0]), y=float(z[1]),
                    message=f"{icao}: ADS-B reports a position where radar sees no aircraft (possible spoofing)",
                ))
        for icao in list(self.ghost_scans):
            if icao not in latest:
                del self.ghost_scans[icao]
        return out

    def _zone_alerts(self, trk: Track, zones: list) -> list[Alert]:
        out: list[Alert] = []
        trk.restricted_zone = False
        if not trk.is_confirmed or trk.klass in ("cooperative", "clutter_suspect"):
            return out
        for z in zones:
            key = (trk.id, z.id)
            if point_in_polygon(float(trk.x[0]), float(trk.x[1]), z.polygon):
                self.zone_inside[key] = self.zone_inside.get(key, 0) + 1
                trk.restricted_zone = True
                if self.zone_inside[key] >= 1:
                    label = "DARK" if trk.klass == "dark" else "unidentified"
                    out.append(Alert(
                        id=f"Z-{z.id}-{trk.id}", level="warning", kind="zone", a=trk.id,
                        x=float(trk.x[0]), y=float(trk.x[1]),
                        message=f"T{trk.id} ({label}, {trk.speed:.0f} m/s) inside restricted zone {z.id}",
                    ))
            else:
                self.zone_inside.pop(key, None)
        return out
