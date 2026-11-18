"""API contract: every streamed frame validates, controls work, bad requests return 4xx."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from orbitron.api.app import create_app
from orbitron.contracts import Frame


def _client():
    return TestClient(create_app())


def test_health_and_scenarios():
    with _client() as c:
        assert c.get("/api/health").json()["status"] == "ok"
        names = {s["name"] for s in c.get("/api/scenarios").json()}
        assert {"normal", "crossing", "dark_glider_conflict", "adsb_spoof", "drone_incursion"} <= names


def test_websocket_ten_valid_frames():
    with _client() as c:
        c.post("/api/control", json={"action": "play", "speed": 16})
        with c.websocket_connect("/ws/stream") as ws:
            scans = []
            for _ in range(10):
                frame = Frame.model_validate_json(ws.receive_text())
                scans.append(frame.scan)
        assert len(scans) == 10
        assert scans[-1] > scans[0]


def test_step_and_pause():
    with _client() as c:
        c.post("/api/control", json={"action": "pause"})
        s0 = c.get("/api/frame").json()["scan"]
        assert c.post("/api/control", json={"action": "step"}).json()["running"] is False
        assert c.get("/api/frame").json()["scan"] == s0 + 1


def test_param_change_affects_next_frame():
    with _client() as c:
        c.post("/api/control", json={"action": "pause"})
        r = c.post("/api/params", json={"clutter_rate": 0, "pd": 1.0})
        assert r.status_code == 200
        c.post("/api/control", json={"action": "step"})
        f = c.get("/api/frame").json()
        assert f["params"]["clutter_rate"] == 0 and f["params"]["pd"] == 1.0
        assert all(p["kind"] == "target" for p in f["plots"])


def test_scenario_switch_and_seed():
    with _client() as c:
        r = c.post("/api/scenario", json={"name": "crossing", "seed": 42})
        assert r.status_code == 200
        f = c.get("/api/frame").json()
        assert f["scenario"] == "crossing" and f["seed"] == 42


def test_bad_requests_return_4xx_and_server_survives():
    with _client() as c:
        assert c.post("/api/control", json={"action": "explode"}).status_code == 422
        assert c.post("/api/control", json={"speed": 1000}).status_code == 422
        assert c.post("/api/control", json={}).status_code == 400
        assert c.post("/api/scenario", json={"name": "nope"}).status_code == 404
        assert c.post("/api/params", json={"pd": 7}).status_code == 422
        assert c.post("/api/params", json={}).status_code == 400
        assert c.post("/api/control", content="not json", headers={"content-type": "application/json"}).status_code == 422
        assert c.get("/api/health").json()["status"] == "ok"


def test_double_reset():
    with _client() as c:
        assert c.post("/api/control", json={"action": "reset"}).status_code == 200
        assert c.post("/api/control", json={"action": "reset"}).status_code == 200
        assert c.get("/api/frame").json()["scan"] == 0


def test_save_example_frame():
    with _client() as c:
        c.post("/api/control", json={"action": "pause"})
        c.post("/api/scenario", json={"name": "dark_glider_conflict", "seed": 7})
        for _ in range(16):
            c.post("/api/control", json={"action": "step"})
        frame = c.get("/api/frame").json()
        Frame.model_validate(frame)
        out = Path(__file__).resolve().parents[2] / "docs" / "example_frame.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(frame, indent=1), encoding="utf-8")
