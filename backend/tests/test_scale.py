"""Upgrade 6: pre-gating gives identical tracking results; report real timing at 200 targets."""
import numpy as np

from orbitron.engine import Engine
from orbitron.scale import run_size
from orbitron.tracking import TrackerConfig


def _run(n, pregate, scans=15):
    e = Engine(f"scale_{n}", 1, tracker_config=TrackerConfig(pregate=pregate), loop=False)
    return [e.step() for _ in range(scans)]


def test_pregating_identical_results():
    for n in (50, 100):
        a, b = _run(n, True), _run(n, False)
        for fa, fb in zip(a, b):
            ta = sorted((t.id, t.status, t.x, t.y) for t in fa.tracks)
            tb = sorted((t.id, t.status, t.x, t.y) for t in fb.tracks)
            assert ta == tb
            assert fa.metrics.rmse_track_m == fb.metrics.rmse_track_m and fa.metrics.id_swaps == fb.metrics.id_swaps


def test_report_ms_at_200_targets():
    r = run_size(200, True, scans=8)
    print(f"\n200 targets on this machine: {r['tracker_ms_mean']} ms mean, {r['tracker_ms_p95']} ms p95 per scan "
          f"(budget 2000 ms), {r['confirmed_tracks']} confirmed tracks")
    assert r["tracker_ms_mean"] > 0 and np.isfinite(r["tracker_ms_p95"])
