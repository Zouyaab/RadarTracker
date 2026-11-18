"""Upgrade 3: track quality and explanations."""
import math
import re

import numpy as np
import pytest
from scipy.stats import chi2

from orbitron import features
from orbitron.engine import LINK_GATE_SIGMA, Engine


@pytest.fixture(autouse=True)
def explain_on(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "explain", True)


def _mean_quality(pd: float, seeds: int = 20, scans: int = 40) -> float:
    vals = []
    for seed in range(seeds):
        e = Engine("normal", seed, {"pd": pd}, loop=False)
        for _ in range(scans):
            f = e.step()
            vals += [t.quality["score"] for t in f.tracks if t.status != "tentative"]
    return float(np.mean(vals))


def test_quality_lower_at_low_pd():
    q_low, q_high = _mean_quality(0.3), _mean_quality(0.9)
    print(f"\nmean confirmed-track quality over 20 seeds: Pd 0.3 -> {q_low:.1f}, Pd 0.9 -> {q_high:.1f}")
    assert q_low < q_high


def test_link_gate_constant_matches_chi2():
    assert abs(LINK_GATE_SIGMA - math.sqrt(chi2.ppf(0.999, 2))) < 1e-3


def _frames(scenario="dark_glider_conflict", seed=3, scans=30):
    e = Engine(scenario, seed, loop=False)
    return [e.step() for _ in range(scans)]


def test_every_confirmed_track_has_explain_and_quality():
    for f in _frames():
        for t in f.tracks:
            if t.status == "tentative":
                continue
            assert t.explain is not None and t.explain["reasons"], t.id
            assert 0 <= t.quality["score"] <= 100 and t.quality["level"] in ("GOOD", "FAIR", "POOR")


def test_explain_text_numbers_match_frame_values():
    checked = 0
    for f in _frames():
        for t in f.tracks:
            ex = t.explain
            if t.status == "tentative" or ex is None:
                continue
            text = " ".join(ex["reasons"])
            if ex["d2"] is not None:
                assert f"P{ex['last_plot_id']} associated at d² = {ex['d2']:.1f} (gate {ex['gate']:.2f}" in text
                assert ex["last_plot_id"] in {p.id for p in f.plots}
                checked += 1
            assert f"{t.speed:.1f} m/s" in text
            if t.klass == "dark":
                m = re.search(r"nearest ADS-B is ([\d.]+) σ away", text)
                assert m is None or abs(float(m.group(1)) - ex["adsb_sigma"]) < 0.051
                assert "so DARK" in text
            if t.klass == "cooperative":
                assert t.icao in text
    for f in _frames():
        for a in f.alerts:
            if a.kind == "conflict":
                ex = a.explain
                assert f"pass {ex['cpa_m']:.0f} m apart" in ex["reason"] and f"in {ex['tcpa_s']:.0f} s" in ex["reason"]
                assert abs(ex["cpa_m"] - a.cpa_m) < 0.1 and abs(ex["tcpa_s"] - a.tcpa_s) < 0.1 and abs(ex["prob"] - a.prob) < 1e-3
                assert a.level.upper() in ex["reason"]
                checked += 1
    assert checked > 50


def test_gate_and_candidates_consistent():
    for f in _frames():
        plots = {p.id: p for p in f.plots}
        for t in f.tracks:
            ex = t.explain
            if t.status == "tentative" or not ex["candidates"]:
                continue
            d2s = [c["d2"] for c in ex["candidates"]]
            assert d2s == sorted(d2s)
            assert all(c["plot_id"] in plots and c["inside"] == (c["d2"] <= ex["gate"]) for c in ex["candidates"])
            if ex["d2"] is not None:  # the associated plot is the cheapest candidate (stage-A tracks)
                assert ex["candidates"][0]["d2"] <= ex["d2"] + 1e-6


def test_flag_off_removes_explain(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "explain", False)
    f = _frames(scans=20)[-1]
    assert all(t.explain is None and t.quality is None for t in f.tracks)
    assert all(a.explain is None for a in f.alerts)
