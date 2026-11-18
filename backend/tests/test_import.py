"""Upgrade 5: CSV import, lat/lon conversion, export."""
import json
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from orbitron import features
from orbitron.engine import Engine
from orbitron.importer import (
    ImportFormatError,
    adsb_csv_from_steps,
    build_source,
    latlon_to_xy,
    parse_plots,
    plots_csv_from_steps,
    xy_to_latlon,
)
from orbitron.sim import Simulator


@pytest.fixture(autouse=True)
def import_on(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "import_export", True)


def _simulate(scans=40, seed=5):
    sim = Simulator("crossing", seed)
    return [sim.step() for _ in range(scans)]


def test_roundtrip_simulate_export_import_matches_tracker():
    steps = _simulate()
    plots_csv, adsb_csv = plots_csv_from_steps(steps), adsb_csv_from_steps(steps)
    direct = Engine("crossing", 5, loop=False)
    for _ in range(40):
        f_direct = direct.step()
    imp = Engine("normal", 0, loop=False)
    imp.load_import(lambda: build_source(plots_csv, adsb_csv, None, None, 30.0, 0.5, 15000.0))
    for _ in range(40):
        f_imp = imp.step()
    a = sorted((t.x, t.y) for t in f_direct.tracks if t.status != "tentative")
    b = sorted((t.x, t.y) for t in f_imp.tracks if t.status != "tentative")
    assert len(a) == len(b) > 0
    worst = max(min(math.hypot(x - u, y - w) for u, w in b) for x, y in a)
    print(f"\nroundtrip: {len(a)} confirmed tracks, worst position difference {worst:.3f} m")
    assert worst < 1.0  # CSV keeps range to 1 mm and azimuth to 1e-6 deg
    assert f_imp.data_source == "imported" and f_direct.data_source == "simulated"
    assert f_imp.truth == [] and f_imp.metrics.rmse_track_m is None  # no truth: N/A
    assert f_imp.consistency is not None and f_imp.consistency["mean_nis"] is not None


def test_bad_csv_messages():
    with pytest.raises(ImportFormatError, match="header must be"):
        parse_plots("time,foo\n1,2\n")
    with pytest.raises(ImportFormatError, match="line 3: column 'range_m' must be a number"):
        parse_plots("t,range_m,az_deg\n0,1000,10\n2,abc,10\n")
    with pytest.raises(ImportFormatError, match="sorted"):
        parse_plots("t,x,y\n2,1,1\n0,1,1\n")
    with pytest.raises(ImportFormatError, match="empty"):
        parse_plots("   ")


def test_latlon_known_points():
    # 1 degree of latitude at 45 deg is 111,132.95 m; 1 degree of longitude is 78,846.8 m (WGS-84).
    _, y = latlon_to_xy(45.5, 0.0, 45.0, 0.0)
    assert y == pytest.approx(111132.95 / 2, rel=2e-3)
    x, _ = latlon_to_xy(45.0, 1.0, 45.0, 0.0)
    assert x == pytest.approx(78846.8, rel=1e-3)
    x, y = latlon_to_xy(0.0, 0.01, 0.0, 0.0)  # equator: 1 deg lon = 111,319.5 m
    assert x == pytest.approx(1113.195, rel=1e-3) and abs(y) < 1e-9
    lat, lon = xy_to_latlon(*latlon_to_xy(24.93, 67.11, 24.9156, 67.0921), 24.9156, 67.0921)
    assert lat == pytest.approx(24.93, abs=1e-9) and lon == pytest.approx(67.11, abs=1e-9)


def test_api_import_labels_and_exports():
    from orbitron.api.app import create_app

    steps = _simulate(20)
    with TestClient(create_app()) as c:
        c.post("/api/control", json={"action": "pause"})
        r = c.post("/api/import", json={"plots_csv": "t,foo\n1,2\n"})
        assert r.status_code == 422 and "header must be" in r.json()["detail"]
        r = c.post("/api/import", json={"plots_csv": plots_csv_from_steps(steps), "adsb_csv": adsb_csv_from_steps(steps)})
        assert r.status_code == 200 and r.json()["scans"] == 20
        for _ in range(12):
            c.post("/api/control", json={"action": "step"})
        f = c.get("/api/frame").json()
        assert f["data_source"] == "imported" and f["scenario"] == "imported" and f["truth"] == []
        csv = c.get("/api/export/tracks.csv").text
        assert csv.startswith("t,track_id,x,y,vx,vy,class,icao") and len(csv.splitlines()) > 5
        gj = c.get("/api/export/tracks.geojson").json()
        assert gj["type"] == "FeatureCollection" and gj["features"]
        assert all(ft["geometry"]["type"] == "LineString" and "class" in ft["properties"] for ft in gj["features"])
        assert c.get("/api/export/alerts.csv").text.startswith("id,kind")


def test_sample_file_parses():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "samples"
    plots = parse_plots((root / "sample_from_simulator.csv").read_text())
    assert len({p[0] for p in plots}) >= 10
