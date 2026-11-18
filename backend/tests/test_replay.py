"""Upgrade 1: record, replay and scrub."""
import json

import pytest
from fastapi.testclient import TestClient

from orbitron import features, recorder
from orbitron.api.app import create_app
from orbitron.contracts import Frame

REPLAY_ONLY_KEYS = ("mode", "replay", "running", "speed")  # added or overwritten when a frame is replayed


def _strip(frame_json: str) -> dict:
    f = json.loads(frame_json)
    for k in REPLAY_ONLY_KEYS:
        f.pop(k, None)
    return f


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setitem(features.FEATURES, "replay", True)
    monkeypatch.setattr(recorder, "RECORDINGS_DIR", tmp_path)
    with TestClient(create_app()) as c:
        c.post("/api/control", json={"action": "pause"})
        c.post("/api/scenario", json={"name": "dark_glider_conflict", "seed": 3})
        yield c


def _record(c, ws, n):
    frames = []
    c.post("/api/record", json={"action": "start"})
    for _ in range(n):
        c.post("/api/control", json={"action": "step"})
        frame = ws.receive_text()  # the new scan
        status = ws.receive_text()  # the play-state re-broadcast of the same scan
        assert json.loads(status)["scan"] == json.loads(frame)["scan"]
        frames.append(frame)
    return frames


def test_record_100_and_replay_identical(client):
    with client.websocket_connect("/ws/stream") as ws:
        ws.receive_text()  # current frame on connect
        live = _record(client, ws, 100)
        r = client.post("/api/record", json={"action": "save", "name": "t100"})
        assert r.status_code == 200 and r.json()["frames"] == 100
        client.post("/api/replay", json={"action": "load", "name": "t100"})
        replayed = [ws.receive_text()]
        for _ in range(99):
            client.post("/api/replay", json={"action": "step", "delta": 1})
            replayed.append(ws.receive_text())
    assert len(replayed) == 100
    for a, b in zip(live, replayed):
        assert _strip(a) == _strip(b)
        assert json.loads(b)["mode"] == "replay"
        Frame.model_validate_json(b)


def test_seek_to_50_returns_frame_50(client):
    with client.websocket_connect("/ws/stream") as ws:
        ws.receive_text()
        live = _record(client, ws, 80)
        client.post("/api/record", json={"action": "save", "name": "seek"})
        client.post("/api/replay", json={"action": "load", "name": "seek"})
        ws.receive_text()
        st = client.post("/api/replay", json={"action": "seek", "index": 50}).json()
        msg = ws.receive_text()
    assert st["replay"]["index"] == 50
    assert _strip(msg) == _strip(live[50])
    assert client.get("/api/replay/frame/50").json() == json.loads(live[50])


def test_alert_ticks_match_frames(client):
    with client.websocket_connect("/ws/stream") as ws:
        ws.receive_text()
        live = _record(client, ws, 40)
    client.post("/api/record", json={"action": "save", "name": "ticks"})
    client.post("/api/replay", json={"action": "load", "name": "ticks"})
    ticks = client.get("/api/replay/timeline").json()["ticks"]
    expected = []
    for i, fr in enumerate(live):
        levels = {a["level"] for a in json.loads(fr)["alerts"]}
        lvl = "warning" if "warning" in levels else "caution" if "caution" in levels else None
        if lvl:
            expected.append((i, lvl))
    assert [(t["index"], t["level"]) for t in ticks] == expected
    assert any(lvl == "warning" for _, lvl in expected)  # the glider conflict warns inside 40 scans


def test_client_joining_during_replay_gets_replay_frame(client):
    for _ in range(6):
        client.post("/api/control", json={"action": "step"})
    client.post("/api/replay", json={"action": "load", "name": "__buffer__"})
    client.post("/api/replay", json={"action": "seek", "index": 2})
    with client.websocket_connect("/ws/stream") as ws:
        first = json.loads(ws.receive_text())
    assert first["mode"] == "replay" and first["replay"]["index"] == 2


def test_buffer_replay_and_live(client):
    for _ in range(5):
        client.post("/api/control", json={"action": "step"})
    st = client.post("/api/replay", json={"action": "load", "name": "__buffer__"}).json()
    assert st["mode"] == "replay" and st["replay"]["total"] >= 5
    assert client.post("/api/replay", json={"action": "live"}).json()["mode"] == "live"


def test_recordings_listed_with_header(client):
    client.post("/api/control", json={"action": "step"})
    client.post("/api/record", json={"action": "save", "name": "listed"})
    recs = client.get("/api/recordings").json()
    assert recs[0]["name"] == "listed" and recs[0]["scenario"] == "dark_glider_conflict" and recs[0]["seed"] == 3
    assert "params" in recs[0]


def test_bad_requests(client):
    assert client.post("/api/record", json={"action": "save", "name": "../evil"}).status_code == 422
    assert client.post("/api/replay", json={"action": "load", "name": "missing"}).status_code == 404
    assert client.post("/api/replay", json={"action": "play"}).status_code == 409


def test_feature_off_returns_404(monkeypatch):
    monkeypatch.setitem(features.FEATURES, "replay", False)
    with TestClient(create_app()) as c:
        assert c.get("/api/recordings").status_code == 404


def test_ring_is_bounded():
    ring = recorder.FrameRing(size=10)
    for i in range(25):
        ring.push(json.dumps({"scan": i}))
    assert len(ring.buf) == 10 and ring.first_index == 15
    assert json.loads(ring.get(24))["scan"] == 24
