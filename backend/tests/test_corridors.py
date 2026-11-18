"""Upgrade 4: approach corridors, alert workflow."""
from collections import deque

import numpy as np
import pytest
from fastapi.testclient import TestClient

from orbitron import features
from orbitron.contracts import Alert
from orbitron.engine import Engine
from orbitron.geometry import point_in_polygon
from orbitron.zones import AlertBook, Runway, ZoneMonitor, corridor_polygons


@pytest.fixture(autouse=True)
def corridors_on(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "corridors", True)


def test_corridor_geometry_east_west_runway():
    zones = {z["id"]: z for z in corridor_polygons(Runway(heading_deg=90.0, length_m=1800.0))}
    assert set(zones) == {"APP09", "APP27", "CIRCUIT"}
    # Approach to runway 09 lies west of the runway: x from -900 to -3900, |y| <= 300.
    west = zones["APP09"]["polygon"]
    xs, ys = [p[0] for p in west], [p[1] for p in west]
    assert min(xs) == pytest.approx(-3900.0) and max(xs) == pytest.approx(-900.0)
    assert min(ys) == pytest.approx(-300.0) and max(ys) == pytest.approx(300.0)
    assert point_in_polygon(-2000.0, 100.0, west) and not point_in_polygon(-2000.0, 400.0, west)
    assert not point_in_polygon(0.0, 0.0, west)  # the runway itself is not the corridor
    east = zones["APP27"]["polygon"]
    assert point_in_polygon(2000.0, -250.0, east) and not point_in_polygon(-2000.0, 0.0, east)


def test_corridor_geometry_rotated_runway():
    zones = {z["id"]: z for z in corridor_polygons(Runway(heading_deg=0.0, length_m=2000.0))}
    assert set(zones) >= {"APP36", "APP18"}
    south = zones["APP36"]["polygon"]  # landing north on 36: approach from the south
    assert point_in_polygon(0.0, -2500.0, south) and not point_in_polygon(0.0, 2500.0, south)
    widths = sorted({round(p[0]) for p in south})
    assert widths == [-300, 300]


class FakeTrack:
    def __init__(self, tid, x, y, vx=0.0, vy=0.0, klass="dark"):
        self.id, self.klass, self.status = tid, klass, "confirmed"
        self.x = np.array([x, y, vx, vy])
        self.speed_hist = deque([10.0] * 5)

    is_confirmed = True
    slow = False

    @property
    def speed(self):
        return float(np.hypot(self.x[2], self.x[3]))

    @property
    def heading(self):
        return float(np.degrees(np.arctan2(self.x[2], self.x[3])) % 360)


def test_dark_track_in_corridor_warns_within_two_scans():
    mon, book = ZoneMonitor(), AlertBook()
    corridors = corridor_polygons(Runway())
    trk = FakeTrack(7, -6000.0, 0.0, vx=20.0)  # flying east along the 09 approach
    seen = []
    for k in range(200):
        out = book.update(2.0 * k, mon.process([trk], corridors))
        inside = point_in_polygon(trk.x[0], trk.x[1], corridors[0]["polygon"])
        seen.append((inside, [a.level for a in out if a.id.startswith("ZC-APP09")]))
        trk.x[0] += 40.0
        if inside:
            break
    first_inside = next(i for i, (ins, _) in enumerate(seen) if ins)
    assert any("warning" in lv for _, lv in seen[first_inside:first_inside + 2])
    # Before entering it was flagged as converging (advisory).
    assert any(a.startswith("ZA-APP09") for a in [a.id for a in mon.process([FakeTrack(8, -5000.0, 0.0, vx=60.0)], corridors)])


def test_cooperative_traffic_in_corridor_is_normal():
    out = ZoneMonitor().process([FakeTrack(1, -2000.0, 0.0, klass="cooperative")], corridor_polygons(Runway()))
    assert out == []


def _alert(aid, level):
    return Alert(id=aid, level=level, kind="conflict", a=1, b=2, x=0.0, y=0.0)


def test_ack_state_machine_and_reescalation():
    book = AlertBook()
    assert book.update(0, [_alert("C-1-2", "advisory")])[0].state == "NEW"
    book.ack("C-1-2", 1)
    assert book.update(2, [_alert("C-1-2", "advisory")])[0].state == "ACKNOWLEDGED"
    assert book.update(4, [_alert("C-1-2", "advisory")])[0].state == "ACKNOWLEDGED"
    assert book.update(6, [_alert("C-1-2", "warning")])[0].state == "NEW"  # level rose: re-escalate
    book.ack("C-1-2", 7)
    assert book.update(8, [_alert("C-1-2", "caution")])[0].state == "ACKNOWLEDGED"  # dropping does not re-alarm
    book.update(10, [])
    assert book.records["C-1-2"].state == "CLEARED"
    assert book.update(12, [_alert("C-1-2", "caution")])[0].state == "NEW"  # a fresh conflict
    with pytest.raises(KeyError):
        book.ack("nope", 0)
    csv = book.csv()
    assert csv.splitlines()[0].startswith("id,kind,level") and "C-1-2" in csv


def test_duplicate_alerts_collapsed():
    out = AlertBook().update(0, [_alert("C-1-2", "advisory"), _alert("C-1-2", "warning")])
    assert len(out) == 1 and out[0].level == "warning"


def test_no_duplicate_alerts_per_pair_over_100_scans():
    for scenario in ("busy_terminal", "crossing"):
        e = Engine(scenario, 4, loop=False)
        for _ in range(100):
            f = e.step()
            ids = [a.id for a in f.alerts]
            assert len(ids) == len(set(ids))
            pairs = [tuple(sorted((a.a, a.b))) for a in f.alerts if a.kind == "conflict"]
            assert len(pairs) == len(set(pairs))
            assert all(a.state in ("NEW", "ACKNOWLEDGED") for a in f.alerts)


def test_api_ack_runway_and_csv():
    from orbitron.api.app import create_app

    with TestClient(create_app()) as c:
        c.post("/api/control", json={"action": "pause"})
        c.post("/api/scenario", json={"name": "dark_glider_conflict", "seed": 7})
        for _ in range(18):
            c.post("/api/control", json={"action": "step"})
        f = c.get("/api/frame").json()
        assert any(z["type"] == "corridor" for z in f["zones"])
        aid = f["alerts"][0]["id"]
        assert c.post(f"/api/alerts/{aid}/ack").json()["state"] == "ACKNOWLEDGED"
        c.post("/api/control", json={"action": "step"})
        st = {a["id"]: a["state"] for a in c.get("/api/frame").json()["alerts"]}
        assert st.get(aid) in ("ACKNOWLEDGED", "NEW", None)
        assert c.post("/api/alerts/missing/ack").status_code == 404
        r = c.get("/api/alerts/log.csv")
        assert r.status_code == 200 and r.text.startswith("id,kind")
        rw = c.post("/api/runway", json={"heading_deg": 0}).json()
        assert {z["id"] for z in rw["zones"]} >= {"APP36", "APP18"}
        assert c.post("/api/runway", json={"heading_deg": 400}).status_code == 422
