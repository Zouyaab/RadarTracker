"""ADS-B fusion, DARK labelling, spoof detection, zone alerts."""
import numpy as np

from orbitron.engine import Engine


def _classes_by_truth(e: Engine, f) -> dict[int, str]:
    klass = {t.id: t.klass for t in f.tracks}
    return {truth_id: klass[tid] for truth_id, tid in e.metrics.assignment.items() if tid in klass}


def test_cooperative_and_dark_labelled():
    """dark_glider_conflict has cooperative aircraft (2, 3) and dark targets (1 glider, 4 drone)."""
    for seed in range(5):
        e = Engine("dark_glider_conflict", seed=seed, loop=False)
        for _ in range(15):  # 28 s: 3 scans to confirm + 10 s without ADS-B + margin
            f = e.step()
        cls = _classes_by_truth(e, f)
        assert cls.get(1) == "dark", (seed, cls)
        assert cls.get(4) == "dark", (seed, cls)
        assert cls.get(2) == "cooperative", (seed, cls)
        assert cls.get(3) == "cooperative", (seed, cls)


def test_spoof_raises_mismatch_quickly():
    """Spoof starts at t = 40 s and drifts 25 m/s; require detection on every seed, report the delay."""
    delays = []
    for seed in range(20):
        e = Engine("adsb_spoof", seed=seed, loop=False)
        for _ in range(60):
            f = e.step()
            if any(a.kind == "adsb_mismatch" for a in f.alerts):
                delays.append(f.t - 40.0)
                break
    print(f"\nspoof detection delay after onset over 20 seeds (s): {delays}")
    assert len(delays) == 20 and max(delays) <= 16.0


def test_spoof_does_not_drag_the_radar_track():
    """The real aircraft must stay tracked where radar sees it while its ADS-B lies."""
    for seed in range(10):
        e = Engine("adsb_spoof", seed=seed, loop=False)
        errs = []
        for _ in range(60):
            f = e.step()
            if f.t >= 60:
                tid = e.metrics.assignment.get(2)
                truth = next(t for t in f.truth if t.id == 2)
                trk = next((t for t in f.tracks if t.id == tid), None)
                if trk:
                    errs.append(np.hypot(trk.x - truth.x, trk.y - truth.y))
        assert len(errs) >= 25 and np.median(errs) < 100, (seed, len(errs), np.median(errs) if errs else None)


def test_no_mismatch_without_spoof():
    for seed in range(5):
        e = Engine("normal", seed=seed, loop=False)
        for _ in range(80):
            assert not any(a.kind == "adsb_mismatch" for a in e.step().alerts)


def test_dropout_keeps_cooperative_label():
    e = Engine("normal", seed=3, loop=False, params={"adsb_dropout": 0.3})
    cls_hist = []
    for k in range(80):
        f = e.step()
        if k >= 15:
            cls_hist.append(_classes_by_truth(e, f).get(2))
    share = sum(c == "cooperative" for c in cls_hist) / len(cls_hist)
    print(f"\ncircuit aircraft labelled cooperative {share:.0%} of scans with 30% ADS-B dropout")
    assert share >= 0.95


def test_adsb_off_means_unknown_not_dark():
    e = Engine("normal", seed=3, loop=False, params={"adsb_enabled": False})
    for _ in range(30):
        f = e.step()
    assert not any(t.klass in ("dark", "cooperative") for t in f.tracks)


def test_fused_rmse_not_worse_than_radar_only():
    fused, radar = [], []
    for seed in range(20):
        for params, out in (({}, fused), ({"adsb_enabled": False}, radar)):
            e = Engine("crossing", seed=seed, loop=False, params=params)
            for _ in range(50):
                f = e.step()
            out.append(f.metrics.rmse_track_m)
    print(f"\nmean track RMSE fused {np.mean(fused):.1f} m vs radar-only {np.mean(radar):.1f} m")
    assert np.mean(fused) <= np.mean(radar)


def test_drone_incursion_zone_alert():
    for seed in range(5):
        e = Engine("drone_incursion", seed=seed, loop=False)
        hit = False
        for _ in range(70):
            f = e.step()
            if any(a.kind == "zone" for a in f.alerts):
                hit = True
                break
        assert hit, seed


def test_cooperative_traffic_over_runway_no_zone_alert():
    e = Engine("normal", seed=1, loop=False)
    for _ in range(150):
        f = e.step()
        for a in f.alerts:
            if a.kind == "zone":
                trk = next(t for t in f.tracks if t.id == a.a)
                assert trk.klass != "cooperative"
