"""JPDA, lost-target recovery, track-event alerts, MOTA and IDF1."""
from collections import deque

import numpy as np
import pytest

from orbitron import features
from orbitron.engine import Engine
from orbitron.metrics import MetricsEvaluator
from orbitron.sim.simulator import TruthSnap
from orbitron.tracking import Measurement, Tracker, TrackerConfig


def _m(x, y, pid, s=30.0):
    return Measurement(x, y, np.eye(2) * s * s, pid)


# ---------- JPDA ----------

def test_jpda_shares_an_ambiguous_plot():
    trk = Tracker(TrackerConfig(use_imm=False, association="jpda", m=3, n=5))
    pid = 0
    for k in range(6):  # two parallel targets 200 m apart flying north
        trk.step(2.0 * k, [_m(0, 100 * k, pid), _m(200, 100 * k, pid + 1)])
        pid += 2
    ids = sorted(trk.tracks)
    assert len(ids) == 2 and all(trk.tracks[i].is_confirmed for i in ids)
    # One plot exactly between them: JPDA pulls both tracks towards it, neither takes it whole.
    xa, xb = trk.tracks[ids[0]].x[0], trk.tracks[ids[1]].x[0]
    trk.step(12.0, [_m(100, 600, 999)])
    assert trk.tracks[ids[0]].x[0] > xa and trk.tracks[ids[1]].x[0] < xb
    assert len(trk.tracks) == 2  # the shared plot does not start a new track


def test_jpda_tracks_crossing_scenario():
    res = {}
    for assoc in ("gnn", "jpda"):
        rm, sw = [], []
        for seed in range(10):
            e = Engine("crossing", seed, tracker_config=TrackerConfig(association=assoc), loop=False)
            for _ in range(50):
                f = e.step()
            rm.append(f.metrics.rmse_track_m)
            sw.append(f.metrics.id_swaps)
        res[assoc] = (float(np.mean(rm)), int(sum(sw)), float(np.mean([f.metrics.rmse_raw_m])))
    print(f"\ncrossing, 10 seeds: GNN RMSE {res['gnn'][0]:.1f} m, swaps {res['gnn'][1]}; "
          f"JPDA RMSE {res['jpda'][0]:.1f} m, swaps {res['jpda'][1]}")
    assert res["jpda"][0] < res["jpda"][2]  # JPDA beats raw plots
    assert res["jpda"][1] <= res["gnn"][1] + 2


# ---------- lost-target recovery ----------

def _gap_run(gap_scans, jump=0.0):
    trk = Tracker(TrackerConfig(use_imm=False, m=3, n=5))
    pid, first_id, t = 0, None, 0.0
    for k in range(40):
        t = 2.0 * k
        x, y = 3000.0 + 50.0 * t, 4000.0
        if 8 <= k < 8 + gap_scans:
            meas = []
        else:
            meas = [_m(x + (jump if k >= 8 + gap_scans else 0.0), y, pid)]
        pid += 1
        trk.step(t, meas)
        if k == 6:
            first_id = next(i for i, tr in trk.tracks.items() if tr.is_confirmed)
    return trk, first_id


def test_reappearing_target_gets_its_old_id():
    trk, first = _gap_run(gap_scans=6)  # 12 s without a plot: deleted after 3 misses, then recovered
    confirmed = [i for i, tr in trk.tracks.items() if tr.is_confirmed]
    assert confirmed == [first] and trk.tracks[first].recovered == 1


def test_different_target_does_not_steal_the_id():
    trk, first = _gap_run(gap_scans=6, jump=3000.0)  # comes back 3 km away: not the same target
    confirmed = [i for i, tr in trk.tracks.items() if tr.is_confirmed]
    assert first not in confirmed and len(confirmed) == 1


def test_recovery_in_engine_keeps_ids(monkeypatch):
    out = {}
    for flag in (False, True):
        monkeypatch.setitem(features.FEATURES, "recovery", flag)
        rec, swaps, idf1 = 0, 0, []
        for seed in range(10):
            e = Engine("stress", seed, loop=False)
            for _ in range(60):
                f = e.step()
                rec += len(e.tracker.recovered)
            swaps += f.metrics.id_swaps
            idf1.append(f.metrics.idf1)
        out[flag] = (rec, swaps, float(np.mean(idf1)))
    print(f"\nstress, 10 seeds: recovery off -> IDF1 {out[False][2]:.3f}; "
          f"on -> {out[True][0]} recoveries, IDF1 {out[True][2]:.3f}")
    assert out[True][0] > 0 and out[False][0] == 0
    assert out[True][2] >= out[False][2]


# ---------- alerts ----------

def test_lost_and_recovered_alerts(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "track_alerts", True)
    monkeypatch.setitem(features.FEATURES, "recovery", True)
    seen = set()
    for seed in range(6):
        e = Engine("stress", seed, loop=False)
        for _ in range(60):
            f = e.step()
            for a in f.alerts:
                seen.add(a.kind)
                if a.kind in ("track_lost", "track_recovered", "manoeuvre", "low_confidence"):
                    assert a.explain and a.explain["reason"] == a.message
    print(f"\nalert kinds seen in stress runs: {sorted(seen)}")
    assert {"track_lost", "track_recovered"} <= seen


def test_low_confidence_alert_at_low_pd(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "track_alerts", True)
    hits = 0
    for seed in range(5):
        e = Engine("normal", seed, {"pd": 0.4}, loop=False)
        for _ in range(40):
            hits += sum(a.kind == "low_confidence" for a in e.step().alerts)
    assert hits > 0


def test_manoeuvre_alert_when_glider_starts_turning(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "track_alerts", True)
    found = 0
    for seed in range(5):
        e = Engine("normal", seed, loop=False)  # circling glider and circuit turns
        for _ in range(60):
            found += sum(a.kind == "manoeuvre" for a in e.step().alerts)
    assert found > 0


def test_system_error_alert(monkeypatch):
    import asyncio
    import json

    from orbitron.api.app import Hub

    monkeypatch.setitem(features.FEATURES, "track_alerts", True)

    async def go():
        hub = Hub()
        await hub.tick()
        sent = []

        async def capture(text):
            sent.append(json.loads(text))

        hub.broadcast = capture
        await hub.report_error(RuntimeError("boom"))
        return sent[0]

    frame = asyncio.run(go())
    a = frame["alerts"][0]
    assert a["kind"] == "system" and a["level"] == "warning" and "RuntimeError" in a["message"]


# ---------- MOTA / IDF1 ----------

class FT:
    def __init__(self, tid, x, y):
        self.id, self.x, self.klass = tid, np.array([x, y, 0.0, 0.0]), "unknown"
        self.speed_hist = deque()

    is_confirmed = True


def _t(i, x):
    return TruthSnap(i, "light", x, 0.0, 0.0, 0.0, True, None, True)


def test_mota_idf1_perfect_and_known_errors():
    ev = MetricsEvaluator()
    for k in range(4):
        m = ev.update(k, [_t(1, 0), _t(2, 5000)], [], [FT(10, 0, 0), FT(11, 5000, 0)], {10, 11}, 0)
    assert m.mota == 1.0 and m.idf1 == 1.0
    ev = MetricsEvaluator()
    # scan 1: both tracked; scan 2: truth 2 missed and one false track far away
    ev.update(0, [_t(1, 0), _t(2, 5000)], [], [FT(10, 0, 0), FT(11, 5000, 0)], {10, 11}, 0)
    m = ev.update(1, [_t(1, 0), _t(2, 5000)], [], [FT(10, 0, 0), FT(99, 9000, 9000)], {10, 99}, 0)
    # GT 4, FN 1, FP 1, IDSW 0 -> MOTA 0.5. IDTP 3 (truth1 x2 + truth2 x1); IDFN 1; IDFP 1 -> IDF1 6/8
    assert m.mota == 0.5
    assert m.idf1 == 0.75
