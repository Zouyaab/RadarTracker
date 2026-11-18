"""Simulator statistics: noise, Pd, clutter rate, determinism, crossing geometry."""
import math

import numpy as np

from orbitron.sim import REGISTRY, Simulator


def _collect_errors(n_scans: int, seeds: int = 20):
    dr, da = [], []
    for seed in range(seeds):
        _collect_seed(Simulator("swarm", seed=seed, params={"clutter_rate": 0.0, "pd": 1.0}), n_scans, dr, da)
    return np.array(dr), np.array(da)


def _collect_seed(sim, n_scans, dr, da):
    for _ in range(n_scans):
        step = sim.step()
        truth = {t.id: t for t in step.truth}
        for p in step.plots:
            tr = truth[p.truth_id]
            r = math.hypot(tr.x, tr.y)
            az = math.degrees(math.atan2(tr.x, tr.y)) % 360
            dr.append(p.range - r)
            da.append((p.az - az + 180) % 360 - 180)


def test_noise_std_matches_parameters():
    dr, da = _collect_errors(30)
    assert len(dr) >= 20000
    assert abs(dr.std() / 30.0 - 1) < 0.05, dr.std()
    assert abs(da.std() / 0.5 - 1) < 0.05, da.std()
    assert abs(dr.mean()) < 1.0


def test_detection_rate_within_three_sigma():
    sim = Simulator("crossing", seed=3, params={"clutter_rate": 0.0})
    hits = opp = 0
    for _ in range(1500):
        step = sim.step()
        for t in step.truth:
            if t.in_coverage and t.kind != "bird":
                opp += 1
        hits += sum(1 for p in step.plots if p.kind == "target" and p.truth_id in {1, 2, 3, 4})
    pd = 0.9
    sigma = math.sqrt(pd * (1 - pd) / opp)
    assert abs(hits / opp - pd) < 3 * sigma, (hits / opp, opp)


def test_clutter_mean_matches_rate():
    sim = Simulator("normal", seed=5, params={"clutter_rate": 6.0})
    counts = [sum(1 for p in sim.step().plots if p.kind == "clutter") for _ in range(3000)]
    assert abs(np.mean(counts) - 6.0) < 3 * math.sqrt(6.0 / 3000)


def test_clutter_inside_coverage():
    sim = Simulator("heavy_clutter", seed=2)
    for _ in range(50):
        for p in sim.step().plots:
            if p.kind == "clutter":
                assert 200 - 1e-6 <= p.range <= 15000 + 1e-6


def test_same_seed_identical_output():
    for name in REGISTRY:
        a, b = Simulator(name, seed=11), Simulator(name, seed=11)
        for _ in range(20):
            sa, sb = a.step(), b.step()
            assert [(p.x, p.y) for p in sa.plots] == [(p.x, p.y) for p in sb.plots]
            assert [(m.x, m.y) for m in sa.adsb] == [(m.x, m.y) for m in sb.adsb]


def test_different_seed_differs():
    a, b = Simulator("normal", seed=1), Simulator("normal", seed=2)
    a.step()
    b.step()
    assert [(p.x, p.y) for p in a.step().plots] != [(p.x, p.y) for p in b.step().plots]


def test_crossing_true_min_separation_near_150m():
    sim = Simulator("crossing", seed=0)
    seps = []
    for _ in range(60):
        s = sim.step()
        tr = {t.id: t for t in s.truth}
        seps.append((s.t, math.hypot(tr[1].x - tr[2].x, tr[1].y - tr[2].y)))
    t_min, d_min = min(seps, key=lambda p: p[1])
    assert abs(d_min - 150.0) < 10.0, d_min
    assert abs(t_min - 60.0) <= 2.0


def test_dark_glider_conflict_geometry():
    sim = Simulator("dark_glider_conflict", seed=0)
    seps = []
    for _ in range(60):
        s = sim.step()
        tr = {t.id: t for t in s.truth}
        assert not tr[1].cooperative and tr[2].cooperative
        seps.append(math.hypot(tr[1].x - tr[2].x, tr[1].y - tr[2].y))
    assert abs(min(seps) - 200.0) < 15.0


def test_adsb_only_for_cooperative_and_spoof_drifts():
    sim = Simulator("adsb_spoof", seed=4)
    offsets = []
    for _ in range(60):
        s = sim.step()
        tr = {t.id: t for t in s.truth}
        for m in s.adsb:
            assert tr[m.truth_id].cooperative
            if m.truth_id == 2 and m.t == s.t:
                offsets.append(math.hypot(m.x - tr[2].x, m.y - tr[2].y))
    assert offsets[0] < 50 and offsets[-1] > 1000


def test_live_param_change():
    sim = Simulator("normal", seed=1)
    sim.step()
    sim.set_params(clutter_rate=0.0, pd=1.0)
    assert all(p.kind == "target" for p in sim.step().plots)
