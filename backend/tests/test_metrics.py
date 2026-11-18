"""Metrics on hand-made data with a known swap, a known false track and a known loss."""
from collections import deque

import numpy as np

from orbitron.metrics import MetricsEvaluator
from orbitron.sim.simulator import RadarPlot, TruthSnap


class FakeTrack:
    def __init__(self, tid, x, y, klass="unknown"):
        self.id, self.x, self.klass, self.status = tid, np.array([x, y, 0.0, 0.0]), klass, "confirmed"
        self.speed_hist = deque()

    @property
    def is_confirmed(self):
        return True


def _truth(tid, x, y, coop=True, kind="light"):
    return TruthSnap(tid, kind, x, y, 0.0, 0.0, coop, None, True)


def test_rmse_and_detection():
    ev = MetricsEvaluator()
    truth = [_truth(1, 1000, 0)]
    plots = [RadarPlot(1, 1030, 40, 0, 0, "target", 1), RadarPlot(2, 5000, 5000, 0, 0, "clutter", -1)]
    m = ev.update(0.0, truth, plots, [FakeTrack(7, 1003, 4)], {7}, 1.0)
    assert m.rmse_raw_m == 50.0
    assert m.rmse_track_m == 5.0
    assert m.improvement_pct == 90.0
    assert m.detection_rate == 1.0


def test_known_swap():
    ev = MetricsEvaluator()
    truth = [_truth(1, 0, 0), _truth(2, 3000, 0)]
    ev.update(0, truth, [], [FakeTrack(10, 0, 0), FakeTrack(11, 3000, 0)], {10, 11}, 0)
    # Track 11 jumps onto target 1 while track 10 is still alive elsewhere: a swap.
    m = ev.update(2, truth, [], [FakeTrack(10, 9000, 9000), FakeTrack(11, 0, 0)], {10, 11}, 0)
    assert m.id_swaps == 1


def test_handover_after_deletion_is_not_swap():
    ev = MetricsEvaluator()
    truth = [_truth(1, 0, 0)]
    ev.update(0, truth, [], [FakeTrack(10, 0, 0)], {10}, 0)
    m = ev.update(2, truth, [], [FakeTrack(12, 0, 0)], {12}, 0)
    assert m.id_swaps == 0


def test_known_false_track_counted_once():
    ev = MetricsEvaluator()
    truth = [_truth(1, 0, 0)]
    for k in range(6):
        m = ev.update(2 * k, truth, [], [FakeTrack(10, 0, 0), FakeTrack(99, 8000, 8000)], {10, 99}, 0)
    assert m.false_tracks == 1


def test_known_loss():
    ev = MetricsEvaluator()
    truth = [_truth(1, 0, 0)]
    ev.update(0, truth, [], [FakeTrack(10, 0, 0)], {10}, 0)
    for k in range(1, 5):
        m = ev.update(2 * k, truth, [], [], set(), 0)
    assert m.track_losses == 1


def test_dark_detection_and_window():
    ev = MetricsEvaluator()
    truth = [_truth(1, 0, 0, coop=False, kind="drone"), _truth(2, 5000, 0, coop=False, kind="bird")]
    ev.update(0, truth, [], [FakeTrack(10, 0, 0, "unknown")], {10}, 0)
    m = ev.update(10, truth, [], [FakeTrack(10, 0, 0, "dark")], {10}, 0)
    assert (m.dark_detected, m.dark_total) == (1, 1)  # birds excluded
    assert m.dark_delay_s == 10.0
    assert m.window.scans == 2
