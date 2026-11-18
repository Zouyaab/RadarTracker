"""Scoring against simulated ground truth (what the judges see on the proof panel).

Each scan, confirmed tracks are assigned to true targets by Hungarian matching on distance with
a 500 m cutoff. From that assignment:
  rmse_raw    sqrt(mean |plot - truth|^2) over target-originated plots (clutter excluded)
  rmse_track  sqrt(mean |track - truth|^2) over assigned pairs
  false_tracks  confirmed tracks with no truth for 3 consecutive scans (each counted once)
  track_losses  a previously tracked target with no track for 3 consecutive scans
  id_swaps    a target's track ID changes while the old track is still alive
Birds are real objects (so their tracks are not false) but are excluded from error, losses and
dark-target scores. Cumulative values plus a rolling window of the last 50 scans.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

from ..contracts import Metrics, MetricValues
from ..sim.simulator import RadarPlot, TruthSnap
from ..tracking.tracker import Track


@dataclass
class ScanRecord:
    raw_sq: float = 0.0
    raw_n: int = 0
    trk_sq: float = 0.0
    trk_n: int = 0
    det_hits: int = 0
    det_opps: int = 0
    false_tracks: int = 0
    id_swaps: int = 0
    track_losses: int = 0
    tracker_ms: float = 0.0
    dark_sq: float = 0.0
    dark_n: int = 0
    gt: int = 0  # MOTA: ground-truth objects
    fn: int = 0  # misses
    fp: int = 0  # unmatched confirmed tracks


@dataclass
class TruthState:
    track_id: int | None = None
    ever_tracked: bool = False
    unassigned: int = 0
    lost: bool = False
    first_seen_t: float | None = None
    dark_found_t: float | None = None


@dataclass
class MetricsEvaluator:
    window: int = 50
    cutoff_m: float = 500.0
    miss_scans: int = 3
    records: deque = field(default_factory=lambda: deque(maxlen=50))
    total: ScanRecord = field(default_factory=ScanRecord)
    truths: dict[int, TruthState] = field(default_factory=dict)
    track_unassigned: dict[int, int] = field(default_factory=dict)
    false_counted: set[int] = field(default_factory=set)
    scans: int = 0
    assignment: dict[int, int] = field(default_factory=dict)  # truth id -> track id this scan
    truth_frames: dict[int, int] = field(default_factory=dict)  # IDF1: frames each true target was visible
    track_frames: dict[int, int] = field(default_factory=dict)  # IDF1: frames each confirmed track existed
    pair_frames: dict[tuple[int, int], int] = field(default_factory=dict)  # IDF1: frames (truth, track) matched

    def idf1(self) -> float | None:
        """IDF1 = 2 IDTP / (2 IDTP + IDFP + IDFN), IDTP from the best one-to-one truth/track ID mapping."""
        if not self.truth_frames:
            return None
        truths = sorted(self.truth_frames)
        tracks = sorted(self.track_frames)
        idtp = 0
        if tracks and self.pair_frames:
            ti = {t: i for i, t in enumerate(truths)}
            ki = {k: j for j, k in enumerate(tracks)}
            M = np.zeros((len(truths), len(tracks)))
            for (tr, tk), n in self.pair_frames.items():
                if tr in ti and tk in ki:
                    M[ti[tr], ki[tk]] = n
            rows, cols = linear_sum_assignment(-M)
            idtp = int(M[rows, cols].sum())
        idfn = sum(self.truth_frames.values()) - idtp
        idfp = sum(self.track_frames.values()) - idtp
        denom = 2 * idtp + idfp + idfn
        return 2 * idtp / denom if denom else None

    def update(
        self,
        t: float,
        truth: list[TruthSnap],
        plots: list[RadarPlot],
        tracks: list[Track],
        alive_ids: set[int],
        tracker_ms: float,
    ) -> Metrics:
        rec = ScanRecord(tracker_ms=tracker_ms)
        self.scans += 1
        truth_by_id = {tr.id: tr for tr in truth}
        visible = [tr for tr in truth if tr.in_coverage]
        scored = {tr.id for tr in visible if tr.kind != "bird"}

        # Raw plot error and detection rate.
        for p in plots:
            if p.truth_id in scored:
                tr = truth_by_id[p.truth_id]
                rec.raw_sq += (p.x - tr.x) ** 2 + (p.y - tr.y) ** 2
                rec.raw_n += 1
                rec.det_hits += 1
        rec.det_opps = len(scored)

        # Track-to-truth assignment.
        confirmed = [tk for tk in tracks if tk.is_confirmed]
        assign: dict[int, int] = {}
        if confirmed and visible:
            D = np.array([[math.hypot(tk.x[0] - tr.x, tk.x[1] - tr.y) for tr in visible] for tk in confirmed])
            rows, cols = linear_sum_assignment(np.where(D <= self.cutoff_m, D, 1e9))
            for r, c in zip(rows, cols):
                if D[r, c] <= self.cutoff_m:
                    assign[visible[c].id] = confirmed[r].id
                    if visible[c].id in scored:
                        rec.trk_sq += D[r, c] ** 2
                        rec.trk_n += 1
                        if not visible[c].cooperative:
                            rec.dark_sq += D[r, c] ** 2
                            rec.dark_n += 1
        self.assignment = assign
        assigned_tracks = set(assign.values())

        # CLEAR-MOT counts (MOTA) and identity counts (IDF1). Birds are real objects: tracks on them are
        # neither false positives nor scored.
        bird_tracks = {assign[tid] for tid in assign if tid not in scored}
        rec.gt = len(scored)
        rec.fn = sum(1 for tid in scored if tid not in assign)
        rec.fp = sum(1 for tk in confirmed if tk.id not in assigned_tracks)
        for tid in scored:
            self.truth_frames[tid] = self.truth_frames.get(tid, 0) + 1
            if tid in assign:
                key = (tid, assign[tid])
                self.pair_frames[key] = self.pair_frames.get(key, 0) + 1
        for tk in confirmed:
            if tk.id not in bird_tracks:
                self.track_frames[tk.id] = self.track_frames.get(tk.id, 0) + 1

        # False tracks.
        for tk in confirmed:
            if tk.id in assigned_tracks:
                self.track_unassigned[tk.id] = 0
            else:
                n = self.track_unassigned.get(tk.id, 0) + 1
                self.track_unassigned[tk.id] = n
                if n >= self.miss_scans and tk.id not in self.false_counted:
                    self.false_counted.add(tk.id)
                    rec.false_tracks += 1
        for tid in list(self.track_unassigned):
            if tid not in alive_ids:
                del self.track_unassigned[tid]

        # Swaps, losses and dark-target detection per true target.
        klass = {tk.id: tk.klass for tk in tracks}
        for tr in visible:
            st = self.truths.setdefault(tr.id, TruthState())
            if st.first_seen_t is None:
                st.first_seen_t = t
            tid = assign.get(tr.id)
            if tid is not None:
                if tr.id in scored and st.track_id is not None and tid != st.track_id and st.track_id in alive_ids:
                    rec.id_swaps += 1
                st.track_id = tid
                st.ever_tracked = True
                st.unassigned = 0
                st.lost = False
                if not tr.cooperative and tr.kind != "bird" and klass.get(tid) == "dark" and st.dark_found_t is None:
                    st.dark_found_t = t
            elif st.ever_tracked:
                st.unassigned += 1
                if st.unassigned >= self.miss_scans and not st.lost and tr.id in scored:
                    st.lost = True
                    rec.track_losses += 1

        self.records.append(rec)
        for name in ("raw_sq", "trk_sq", "tracker_ms", "dark_sq"):
            setattr(self.total, name, getattr(self.total, name) + getattr(rec, name))
        for name in ("raw_n", "trk_n", "det_hits", "det_opps", "false_tracks", "id_swaps", "track_losses", "dark_n",
                     "gt", "fn", "fp"):
            setattr(self.total, name, getattr(self.total, name) + getattr(rec, name))

        dark_states = [
            st for tid, st in self.truths.items()
            if tid in truth_by_id and not truth_by_id[tid].cooperative and truth_by_id[tid].kind != "bird"
        ]
        dark_total = len(dark_states)
        found = [st for st in dark_states if st.dark_found_t is not None]
        delays = [st.dark_found_t - st.first_seen_t for st in found]
        extra = {
            "dark_detected": len(found),
            "dark_total": dark_total,
            "dark_delay_s": round(float(np.mean(delays)), 1) if delays else None,
            "confirmed_tracks": len(confirmed),
        }
        cum = self._values(self.total, self.scans, tracker_ms, extra)
        idf1 = self.idf1()
        cum.idf1 = round(idf1, 3) if idf1 is not None else None  # identity score over the whole run
        win = ScanRecord()
        for r in self.records:
            for name in vars(win):
                setattr(win, name, getattr(win, name) + getattr(r, name))
        window = self._values(win, len(self.records), tracker_ms, extra)
        return Metrics(**cum.model_dump(), window=window)

    @staticmethod
    def _values(r: ScanRecord, scans: int, tracker_ms: float, extra: dict) -> MetricValues:
        raw = math.sqrt(r.raw_sq / r.raw_n) if r.raw_n else None
        trk = math.sqrt(r.trk_sq / r.trk_n) if r.trk_n else None
        imp = (1.0 - trk / raw) * 100.0 if raw and trk is not None else None
        return MetricValues(
            rmse_raw_m=round(raw, 1) if raw is not None else None,
            rmse_track_m=round(trk, 1) if trk is not None else None,
            improvement_pct=round(imp, 1) if imp is not None else None,
            detection_rate=round(r.det_hits / r.det_opps, 3) if r.det_opps else None,
            dark_rmse_m=round(math.sqrt(r.dark_sq / r.dark_n), 1) if r.dark_n else None,
            mota=round(1.0 - (r.fn + r.fp + r.id_swaps) / r.gt, 3) if r.gt else None,
            false_tracks=r.false_tracks,
            id_swaps=r.id_swaps,
            track_losses=r.track_losses,
            tracker_ms=round(tracker_ms, 2),
            scans=scans,
            **extra,
        )
