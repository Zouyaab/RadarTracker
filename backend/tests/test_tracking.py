"""Tracker maths: convergence, NEES consistency, gating, M-of-N logic, crossing ID swaps."""
import math

import numpy as np
from scipy.stats import chi2

from orbitron.sim import Simulator
from orbitron.tracking import (
    KalmanCV,
    Measurement,
    Tracker,
    TrackerConfig,
    cv_process_noise,
    cv_transition,
    gnn_assign,
    mahalanobis_matrix,
    polar_measurement_cov,
)


def _meas(x, y, sigma=30.0, pid=0):
    return Measurement(x, y, np.eye(2) * sigma**2, pid)


def test_polar_cov_matches_jacobian():
    R = polar_measurement_cov(10000.0, 0.0, 30.0, math.radians(0.5))
    # bearing north: range error along y, cross-range r*sa along x
    assert math.isclose(R[1, 1], 900.0)
    assert math.isclose(R[0, 0], (10000 * math.radians(0.5)) ** 2)
    assert abs(R[0, 1]) < 1e-9


def test_noise_free_cv_converges_below_1m():
    kf = KalmanCV(np.array([0.0, 0.0, 0.0, 0.0]), np.diag([900, 900, 6400, 6400.0]), q=0.01)
    v = np.array([40.0, -25.0])
    for k in range(1, 21):
        kf.predict(2.0)
        z = v * 2.0 * k
        kf.update(z, np.eye(2) * 900.0)
    truth = np.array([*(v * 40.0), *v])
    assert np.linalg.norm(kf.x[:2] - truth[:2]) < 1.0, kf.x


def test_nees_inside_chi2_bounds():
    """Truth driven by the same white-acceleration model the filter assumes, 200 Monte Carlo runs."""
    rng = np.random.default_rng(42)
    q, dt, n_steps, runs = 1.0, 2.0, 40, 200
    R = np.eye(2) * 900.0
    F, Q = cv_transition(dt), cv_process_noise(dt, q)
    Lq = np.linalg.cholesky(Q + 1e-12 * np.eye(4))
    nees_end = []
    for _ in range(runs):
        x = np.array([1000.0, 2000.0, 30.0, -10.0])
        P0 = np.diag([900.0, 900.0, 400.0, 400.0])
        kf = KalmanCV(x + np.linalg.cholesky(P0) @ rng.normal(size=4), P0, q)
        for _ in range(n_steps):
            x = F @ x + Lq @ rng.normal(size=4)
            kf.predict(dt)
            kf.update(x[:2] + 30.0 * rng.normal(size=2), R)
        e = kf.x - x
        nees_end.append(e @ np.linalg.solve(kf.P, e))
    mean = float(np.mean(nees_end))
    lo, hi = chi2.ppf(0.025, 4 * runs) / runs, chi2.ppf(0.975, 4 * runs) / runs
    print(f"\nmean NEES = {mean:.3f}, 95% bounds [{lo:.3f}, {hi:.3f}]")
    assert lo <= mean <= hi


def test_gate_rejects_outside_plot():
    d2 = mahalanobis_matrix(np.array([[0.0, 0.0]]), np.array([np.eye(2) * 100.0]),
                            np.array([[0.0, 40.0], [0.0, 400.0]]), np.array([np.eye(2) * 100.0] * 2))
    pairs, rows, cols = gnn_assign(d2, chi2.ppf(0.99, 2))
    assert pairs == [(0, 0)] and cols == [1]
    pairs, _, _ = gnn_assign(d2[:, 1:], chi2.ppf(0.99, 2))
    assert pairs == []


def test_hungarian_is_global_not_greedy():
    # Greedy would give row 0 -> col 0 (cost 1) and row 1 -> col 1 (cost 8): total 9.
    d2 = np.array([[1.0, 2.0], [2.0, 8.0]])
    pairs, _, _ = gnn_assign(d2, 9.21)
    assert sorted(pairs) == [(0, 1), (1, 0)]


def test_default_confirms_on_fourth_hit():
    trk = Tracker()
    for k in range(3):
        trk.step(2.0 * k, [_meas(5000, 5000)])
    tid = next(iter(trk.tracks))
    assert trk.tracks[tid].status == "tentative"
    trk.step(6.0, [_meas(5000, 5000)])
    assert trk.tracks[tid].status == "confirmed"


def test_confirm_on_third_hit_and_delete_on_third_miss():
    trk = Tracker(TrackerConfig(use_imm=False, m=3, n=5))
    trk.step(0.0, [_meas(5000, 5000)])
    tid = next(iter(trk.tracks))
    assert trk.tracks[tid].status == "tentative"
    trk.step(2.0, [_meas(5000, 5000)])
    assert trk.tracks[tid].status == "tentative"
    trk.step(4.0, [_meas(5000, 5000)])
    assert trk.tracks[tid].status == "confirmed"
    trk.step(6.0, [])
    assert trk.tracks[tid].status == "coasting"
    trk.step(8.0, [])
    assert tid in trk.tracks
    trk.step(10.0, [])
    assert tid not in trk.tracks


def test_three_of_five_with_gaps_and_tentative_drop():
    trk = Tracker(TrackerConfig(use_imm=False, m=3, n=5))
    seq = [True, False, True, False, True]  # 3 hits in 5 scans -> confirmed on the 5th
    tid = None
    for k, hit in enumerate(seq):
        trk.step(2.0 * k, [_meas(5000, 5000)] if hit else [])
        tid = tid or next(iter(trk.tracks))
    assert trk.tracks[tid].status == "confirmed"
    trk2 = Tracker(TrackerConfig(use_imm=False, m=3, n=5))
    trk2.step(0.0, [_meas(5000, 5000)])
    trk2.step(2.0, [])
    trk2.step(4.0, [])
    assert trk2.tracks  # 1 hit + 2 possible remaining = 3, still reachable
    trk2.step(6.0, [])
    assert not trk2.tracks  # can no longer reach 3 of 5


def test_ids_never_reused():
    trk = Tracker()
    seen = set()
    for k in range(30):
        trk.step(2.0 * k, [_meas(1000.0 * (k % 5) + 3000, 4000, pid=k)])
        seen |= set(trk.tracks)
    assert trk.next_id == max(seen) + 1


def _run_sim_tracker(scenario, seed, scans, params=None, cfg=None):
    sim = Simulator(scenario, seed=seed, params=params)
    trk = Tracker(cfg)
    out = []
    for _ in range(scans):
        s = sim.step()
        p = sim.params
        meas = [Measurement(pl.x, pl.y, polar_measurement_cov(pl.range, math.radians(pl.az), p.range_sigma,
                                                               math.radians(p.az_sigma_deg)), pl.id) for pl in s.plots]
        trk.step(s.t, meas)
        out.append((s, {tid: tr.x.copy() for tid, tr in trk.tracks.items() if tr.is_confirmed}))
    return out


def test_tracks_beat_raw_error():
    run = _run_sim_tracker("normal", 3, 80)
    raw, trk = [], []
    for s, tracks in run[10:]:
        truth = {t.id: t for t in s.truth}
        for p in s.plots:
            if p.truth_id > 0 and truth[p.truth_id].kind != "bird":
                raw.append(math.hypot(p.x - truth[p.truth_id].x, p.y - truth[p.truth_id].y))
        for t in s.truth:
            if t.kind == "bird" or not t.in_coverage:
                continue
            d = [math.hypot(x[0] - t.x, x[1] - t.y) for x in tracks.values()]
            if d and min(d) < 500:
                trk.append(min(d))
    rmse_raw = math.sqrt(np.mean(np.square(raw)))
    rmse_trk = math.sqrt(np.mean(np.square(trk)))
    print(f"\nraw RMSE {rmse_raw:.1f} m, track RMSE {rmse_trk:.1f} m")
    assert rmse_trk < rmse_raw


def _glider_rmse(cfg, seed):
    errs = []
    for s, tracks in _run_sim_tracker("normal", seed, 120, cfg=cfg)[10:]:
        g = next(t for t in s.truth if t.id == 1)
        d = [math.hypot(x[0] - g.x, x[1] - g.y) for x in tracks.values()]
        if d and min(d) < 500:
            errs.append(min(d) ** 2)
    return math.sqrt(np.mean(errs))


def test_imm_beats_cv_on_circling_glider():
    """Circling glider (11 deg per scan): 3-model IMM vs single CV over 10 seeds."""
    imm = [_glider_rmse(TrackerConfig(), s) for s in range(10)]
    cv = [_glider_rmse(TrackerConfig(use_imm=False), s) for s in range(10)]
    print(f"\nglider RMSE: IMM {np.mean(imm):.1f} m, CV {np.mean(cv):.1f} m")
    assert np.mean(imm) < np.mean(cv)


def test_no_track_loss_normal_scenario():
    """Pd 0.9: count confirmed-track deletions of real targets over 200 scans (report, assert small)."""
    sim = Simulator("normal", seed=21)
    trk = Tracker()
    losses = 0
    owner: dict[int, int] = {}
    for _ in range(200):
        s = sim.step()
        p = sim.params
        meas = [Measurement(pl.x, pl.y, polar_measurement_cov(pl.range, math.radians(pl.az), p.range_sigma,
                                                               math.radians(p.az_sigma_deg)), pl.id) for pl in s.plots]
        confirmed_before = {tid for tid, tr in trk.tracks.items() if tr.is_confirmed}
        p2t = trk.step(s.t, meas)
        kinds = {t.id: t.kind for t in s.truth if t.in_coverage}
        for pl in s.plots:
            if pl.truth_id > 0 and pl.id in p2t:
                owner.setdefault(p2t[pl.id], pl.truth_id)
        losses += sum(
            1 for tid in trk.deleted
            if tid in confirmed_before and kinds.get(owner.get(tid, -1)) not in (None, "bird")
        )
    print(f"\nconfirmed tracks of real aircraft dropped over 200 scans: {losses}")
    assert losses <= 2
