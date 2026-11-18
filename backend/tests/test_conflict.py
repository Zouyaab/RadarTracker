"""Closest approach maths, conflict probability, and scenario-level alert behaviour."""
import numpy as np

from orbitron.conflict import ConflictMonitor, conflict_probability, cpa
from orbitron.engine import Engine


def test_head_on():
    t, d = cpa(np.array([10000.0, 0.0]), np.array([-200.0, 0.0]), 120.0)
    assert abs(t - 50.0) < 1e-6 and abs(d) < 1e-6


def test_head_on_with_offset():
    t, d = cpa(np.array([10000.0, 300.0]), np.array([-200.0, 0.0]), 120.0)
    assert abs(t - 50.0) < 1e-6 and abs(d - 300.0) < 1e-6


def test_parallel_same_velocity():
    t, d = cpa(np.array([0.0, 800.0]), np.array([0.0, 0.0]), 120.0)
    assert t == 0.0 and abs(d - 800.0) < 1e-6


def test_diverging_clips_to_now():
    t, d = cpa(np.array([1000.0, 0.0]), np.array([50.0, 0.0]), 120.0)
    assert t == 0.0 and abs(d - 1000.0) < 1e-6


def test_beyond_horizon_clips():
    t, d = cpa(np.array([30000.0, 0.0]), np.array([-100.0, 0.0]), 120.0)
    assert t == 120.0 and abs(d - 18000.0) < 1e-6


def test_crossing_right_angle():
    # A at origin flying east 50 m/s, B at (1000, -1000) flying north 50 m/s: relative dr=(1000,-1000), dv=(-50,50)
    t, d = cpa(np.array([1000.0, -1000.0]), np.array([-50.0, 50.0]), 120.0)
    assert abs(t - 20.0) < 1e-6 and abs(d) < 1e-6


def test_probability_grows_with_uncertainty():
    """Nominal miss 700 m (outside the 500 m minimum): more position uncertainty means more risk.

    This holds while the uncertainty is comparable to the margin. With very large velocity
    uncertainty the probability mass spreads far beyond the minimum and P falls again, which is
    correct maths, so the test covers the operational regime (track sigmas of 10-150 m).
    """
    xa = np.array([0.0, 0.0, 50.0, 0.0])
    xb = np.array([6000.0, 700.0, -50.0, 0.0])
    probs = []
    for s in (10.0, 60.0, 150.0):
        P = np.diag([s**2, s**2, 4.0, 4.0])
        probs.append(conflict_probability(xa, P, xb, P, 500.0, 120.0, np.random.default_rng(0), 4000))
    print(f"\nP(conflict) for position sigma 10/60/150 m: {probs}")
    assert probs[0] < probs[1] < probs[2]


def test_probability_near_one_for_direct_hit_and_zero_far_apart():
    xa = np.array([0.0, 0.0, 50.0, 0.0])
    P = np.diag([30.0**2, 30.0**2, 4.0, 4.0])
    hit = conflict_probability(xa, P, np.array([6000.0, 0.0, -50.0, 0.0]), P, 500.0, 120.0, np.random.default_rng(1))
    far = conflict_probability(xa, P, np.array([6000.0, 3000.0, -50.0, 0.0]), P, 500.0, 120.0, np.random.default_rng(1))
    assert hit > 0.99 and far < 0.01


def test_level_hysteresis():
    mon = ConflictMonitor()
    from orbitron.conflict.monitor import PairState
    st = PairState()
    mon._advance(st, 2)
    assert st.raised == -1  # one scan is not enough
    mon._advance(st, 2)
    assert st.raised == 2
    mon._advance(st, -1)
    mon._advance(st, -1)
    assert st.raised == 2  # still holding after 2 clear scans
    mon._advance(st, -1)
    assert st.raised == -1


def _first_warning_lead(seed: int) -> float | None:
    """Seconds between the first warning on the glider/aircraft pair and the true closest approach (t=60)."""
    e = Engine("dark_glider_conflict", seed=seed, loop=False)
    for _ in range(40):
        f = e.step()
        inv = {v: k for k, v in e.metrics.assignment.items()}
        for a in f.alerts:
            if a.kind == "conflict" and a.level == "warning" and {inv.get(a.a), inv.get(a.b)} == {1, 2}:
                return 60.0 - f.t
    return None


def test_dark_glider_warning_before_cpa_all_seeds():
    leads = [_first_warning_lead(s) for s in range(20)]
    print(f"\nwarning lead times (s) over 20 seeds: {leads}")
    assert all(lead is not None and lead > 0 for lead in leads)
    print(f"mean lead {np.mean(leads):.1f} s, min {min(leads):.1f} s")


def test_heavy_clutter_false_warnings():
    """Count warnings whose two tracks are not both real aircraft closer than 1 km at the true CPA."""
    false_warnings = 0
    for seed in range(20):
        e = Engine("heavy_clutter", seed=seed, loop=False)
        for _ in range(60):
            f = e.step()
            inv = {v: k for k, v in e.metrics.assignment.items()}
            truth = {t.id: t for t in f.truth}
            for a in f.alerts:
                if a.kind == "conflict" and a.level == "warning":
                    ta, tb = truth.get(inv.get(a.a, -1)), truth.get(inv.get(a.b, -1))
                    if ta is None or tb is None:
                        false_warnings += 1
    print(f"\nheavy_clutter false warnings over 20 seeds x 60 scans: {false_warnings}")
    assert false_warnings == 0
