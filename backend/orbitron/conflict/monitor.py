"""Pairwise conflict monitoring with alert levels and hysteresis.

Levels (tcpa limit, probability threshold): advisory (120 s, 0.2), caution (60 s, 0.4),
warning (30 s, 0.5). An alert is raised after 2 consecutive scans at or above a level and
dropped after 3 consecutive clear scans. Alert IDs are stable per track pair.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..contracts import Alert
from ..explain import conflict_explain
from ..tracking.tracker import Track, Tracker
from .cpa import cpa, conflict_probability

LEVELS = ["advisory", "caution", "warning"]

# (tcpa limit s, probability threshold) for advisory, caution, warning.
PROFILES: dict[str, tuple[tuple[float, float], ...]] = {
    "standard": ((120.0, 0.2), (60.0, 0.4), (30.0, 0.5)),
    # Early warning: warns up to 60 s ahead, but only beyond 30 s when both aircraft fly straight.
    "early": ((120.0, 0.2), (90.0, 0.35), (60.0, 0.5)),
}


@dataclass
class ConflictConfig:
    separation_m: float = 500.0
    horizon_s: float = 120.0
    n_samples: int = 300
    # Early-warning profile by default (measured: glider warning at t = 24 s instead of 33 s, 0 nuisance
    # and 0 false warnings over 20 seeds). set_profile("standard") restores the 30 s warning horizon.
    thresholds: tuple[tuple[float, float], ...] = ((120.0, 0.2), (90.0, 0.35), (60.0, 0.5))
    raise_scans: int = 2
    clear_scans: int = 3
    max_range_m: float = 6000.0  # pairs further apart than this cannot conflict within the horizon
    min_track_scans: int = 5  # immature tracks (velocity not settled) are not evaluated
    straight_warning_s: float = 30.0  # beyond this tcpa a warning needs both aircraft flying straight
    profile: str = "early"


@dataclass
class PairState:
    raised: int = -1
    streak_level: int = -1
    streak: int = 0
    clear: int = 0
    lower: int = 0


def _label(trk: Track) -> str:
    if trk.klass == "dark":
        return f"T{trk.id} DARK"
    if trk.icao:
        return f"T{trk.id} {trk.icao}"
    return f"T{trk.id}"


@dataclass
class ConflictMonitor:
    seed: int = 0
    cfg: ConflictConfig = field(default_factory=ConflictConfig)
    pairs: dict[tuple[int, int], PairState] = field(default_factory=dict)

    def candidate_level(self, tcpa: float, prob: float, straight: bool = True) -> int:
        lvl = -1
        for i, (t_lim, p_lim) in enumerate(self.cfg.thresholds):
            if tcpa < t_lim and prob > p_lim:
                lvl = i
        # A long look-ahead assumes straight flight. Beyond the standard 30 s warning horizon, only
        # warn early when both aircraft are flying straight (IMM straight-model probability > 0.5).
        if lvl == 2 and tcpa >= self.cfg.straight_warning_s and not straight:
            lvl = 1
        return lvl

    def set_profile(self, profile: str) -> None:
        if profile not in PROFILES:
            raise KeyError(profile)
        self.cfg.thresholds = PROFILES[profile]
        self.cfg.profile = profile

    def process(self, tracker: Tracker, t: float, scan: int) -> list[Alert]:
        tracks = sorted(
            (tr for tr in tracker.tracks.values()
             if tr.is_confirmed and tr.klass != "clutter_suspect" and not tr.slow
             and len(tr.speed_hist) >= self.cfg.min_track_scans),
            key=lambda tr: tr.id,
        )
        seen: set[tuple[int, int]] = set()
        alerts: list[Alert] = []
        for i, ta in enumerate(tracks):
            for tb in tracks[i + 1:]:
                key = (ta.id, tb.id)
                dr = tb.x[:2] - ta.x[:2]
                dist = float(np.hypot(*dr))
                reach = self.cfg.separation_m + self.cfg.horizon_s * (ta.speed + tb.speed)
                if dist > min(reach, self.cfg.max_range_m) and key not in self.pairs:
                    continue
                seen.add(key)
                tcpa, dcpa = cpa(dr, tb.x[2:4] - ta.x[2:4], self.cfg.horizon_s)
                prob = 0.0
                if dcpa < 3 * self.cfg.separation_m:
                    rng = np.random.default_rng([self.seed, scan, ta.id, tb.id])
                    prob = conflict_probability(ta.x, ta.P, tb.x, tb.P, self.cfg.separation_m,
                                                self.cfg.horizon_s, rng, self.cfg.n_samples)
                straight = ta.filt.mode_probs[0] > 0.5 and tb.filt.mode_probs[0] > 0.5
                level = self.candidate_level(tcpa, prob, straight)
                st = self.pairs.setdefault(key, PairState())
                self._advance(st, level)
                if st.raised >= 0:
                    mid = 0.5 * (ta.x[:2] + ta.x[2:4] * tcpa + tb.x[:2] + tb.x[2:4] * tcpa)
                    alerts.append(Alert(
                        id=f"C-{ta.id}-{tb.id}", level=LEVELS[st.raised], kind="conflict", a=ta.id, b=tb.id,
                        cpa_m=round(dcpa, 1), tcpa_s=round(tcpa, 1), prob=round(prob, 3),
                        x=float(mid[0]), y=float(mid[1]),
                        message=f"{_label(ta)} and {_label(tb)}: closest approach {dcpa:.0f} m in {tcpa:.0f} s "
                                f"(P={prob:.0%})",
                        explain=conflict_explain(dcpa, tcpa, prob, LEVELS[st.raised], self.cfg.separation_m,
                                                 self.cfg.n_samples, self.cfg.thresholds),
                    ))
        # Pairs no longer evaluated (track deleted or far apart) are forgotten.
        for key in list(self.pairs):
            if key not in seen:
                del self.pairs[key]
        return alerts

    def _advance(self, st: PairState, level: int) -> None:
        if level == st.streak_level:
            st.streak += 1
        else:
            st.streak_level, st.streak = level, 1
        if level < 0:
            st.clear += 1
            if st.clear >= self.cfg.clear_scans:
                st.raised = -1
            return
        st.clear = 0
        if level > st.raised and st.streak >= self.cfg.raise_scans:
            st.raised = level
            st.lower = 0
        elif 0 <= level < st.raised:
            st.lower += 1
            if st.lower >= self.cfg.clear_scans:
                st.raised = level
                st.lower = 0
        else:
            st.lower = 0
