"""FastAPI server: WebSocket frame stream plus REST controls.

One background asyncio task owns the Engine and broadcasts each Frame to every connected
client, so all screens stay in sync. Scans run every scan_period / speed seconds of wall time.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from .. import __version__, features
from ..benchmark import RESULTS_PATH, render_report, run_benchmark, save
from ..calibration.compare import compare_calibration
from ..importer import ImportFormatError, build_source
from ..scale import SCALE_PATH
from ..contracts import (
    CalibrationRequest,
    ControlRequest,
    ImportRequest,
    ParamsUpdate,
    RecordRequest,
    ReplayRequest,
    RunwayRequest,
    ScenarioRequest,
)
from ..recorder import FrameRing, ReplayState, list_recordings, load_recording, save_recording
from ..engine import Engine
from ..sim import REGISTRY, scenario_catalog

FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


class Hub:
    """Shared state: engine, play state, connected clients."""

    def __init__(self) -> None:
        self.engine = Engine(os.environ.get("ORBITRON_SCENARIO", "normal"), int(os.environ.get("ORBITRON_SEED", "7")))
        self.running = os.environ.get("ORBITRON_AUTOPLAY", "1") != "0"
        self.speed = float(os.environ.get("ORBITRON_SPEED", "1"))
        self.clients: set[WebSocket] = set()
        self.lock = asyncio.Lock()
        self.last_json: str | None = None
        self.wake = asyncio.Event()
        self.ring = FrameRing()  # upgrade 1: last 2000 live frames
        self.replay: ReplayState | None = None  # upgrade 1: set while replaying

    async def tick(self) -> None:
        if self.replay is not None:  # the live engine is frozen while a replay is on screen
            return
        async with self.lock:
            frame = self.engine.step()
            frame.running, frame.speed = self.running, self.speed
            self.last_json = frame.model_dump_json()
            if features.enabled("replay"):
                self.ring.push(self.last_json)
        await self.broadcast(self.last_json)

    async def report_error(self, exc: Exception) -> None:
        """System alert: re-send the last good frame with a 'system' warning so operators see the fault."""
        self.errors = getattr(self, "errors", 0) + 1
        if self.last_json is None or not features.enabled("track_alerts"):
            return
        data = json.loads(self.last_json)
        msg = f"System error in scan processing ({type(exc).__name__}); showing the last good scan. Errors so far: {self.errors}"
        data["alerts"] = [a for a in data.get("alerts", []) if a.get("kind") != "system"]
        data["alerts"].insert(0, {"id": "SYS-1", "level": "warning", "kind": "system", "a": None, "b": None,
                                  "cpa_m": None, "tcpa_s": None, "prob": None, "x": 0.0, "y": 0.0, "message": msg,
                                  "explain": {"reason": msg}, "state": "NEW"})
        await self.broadcast(json.dumps(data))

    async def send_replay_frame(self) -> None:
        if self.replay is not None:
            await self.broadcast(self.replay.current_json())

    async def broadcast(self, text: str) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:  # client went away mid-send
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def broadcast_status(self) -> None:
        """Push play/speed changes immediately by re-sending the last frame with the new state."""
        if self.replay is not None:
            await self.send_replay_frame()
            return
        if self.last_json is None:
            return
        data = json.loads(self.last_json)
        data["running"], data["speed"] = self.running, self.speed
        self.last_json = json.dumps(data)
        await self.broadcast(self.last_json)

    async def run(self) -> None:
        await self.tick()  # first frame immediately so new clients see something
        while True:
            rp = self.replay
            if rp is not None:
                if rp.playing:
                    woken = True
                    try:
                        await asyncio.wait_for(self.wake.wait(), timeout=self.engine.sim.params.scan_period / rp.speed)
                    except asyncio.TimeoutError:
                        woken = False
                    self.wake.clear()
                    if not woken and self.replay is rp and rp.playing:
                        if rp.index >= rp.total - 1:
                            rp.playing = False
                        else:
                            rp.index += 1
                        await self.send_replay_frame()
                else:
                    await self.wake.wait()
                    self.wake.clear()
                continue
            period = self.engine.sim.params.scan_period / self.speed
            if self.running:
                woken = True
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=period)
                except asyncio.TimeoutError:
                    woken = False
                self.wake.clear()
                if not woken:  # a wake-up (control change) restarts the timer instead of adding a scan
                    try:
                        await self.tick()
                    except Exception as exc:  # never let one bad scan kill the stream
                        print(f"[orbitron] scan failed: {exc!r}")
                        await self.report_error(exc)
            else:
                await self.wake.wait()
                self.wake.clear()


def create_app() -> FastAPI:
    hub = Hub()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(hub.run())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Orbitron", version=__version__, lifespan=lifespan)
    app.state.hub = hub
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        e = hub.engine
        return {"status": "ok", "version": __version__, "scenario": e.scenario, "seed": e.seed, "t": e.sim.t,
                "running": hub.running, "speed": hub.speed, "clients": len(hub.clients),
                "mode": "replay" if hub.replay else "live", "features": dict(features.FEATURES)}

    @app.get("/api/scenarios")
    async def scenarios() -> list[dict[str, str]]:
        return scenario_catalog()

    @app.get("/api/frame")
    async def frame() -> JSONResponse:
        if hub.last_json is None:
            raise HTTPException(503, "no frame yet")
        return JSONResponse(json.loads(hub.last_json))

    @app.get("/api/events")
    async def events() -> list[dict[str, Any]]:
        return hub.engine.event_log[-100:]

    @app.get("/api/features")
    async def get_features() -> dict[str, bool]:
        return dict(features.FEATURES)

    # ---------- upgrade 1: record, replay, scrub ----------

    def _need(flag: str) -> None:
        if not features.enabled(flag):
            raise HTTPException(404, f"feature '{flag}' is switched off")

    def _replay_status() -> dict[str, Any]:
        rp = hub.replay
        return {
            "mode": "replay" if rp else "live",
            "recording": hub.ring.recording,
            "buffer_frames": len(hub.ring.buf),
            "replay": None if rp is None else {"name": rp.name, "index": rp.index, "total": rp.total,
                                               "playing": rp.playing, "speed": rp.speed},
        }

    @app.post("/api/record")
    async def record(req: RecordRequest) -> dict[str, Any]:
        _need("replay")
        if req.action == "start":
            hub.ring.start()
        elif req.action == "stop":
            hub.ring.stop()
        elif req.action == "clear":
            hub.ring.clear()
        elif req.action == "save":
            frames = hub.ring.session_frames()
            try:
                path = save_recording(frames, req.name or "")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            hub.ring.stop()
            return {**_replay_status(), "saved": path.name, "frames": len(frames)}
        return _replay_status()

    # ---------- upgrade 2: ADS-B-aided radar calibration ----------

    @app.post("/api/calibration")
    async def calibration(req: CalibrationRequest) -> dict[str, Any]:
        _need("calibration")
        async with hub.lock:
            hub.engine.set_calibration(req.enabled, req.reset)
            p = hub.engine.sim.params
            return hub.engine.calibration.state((p.range_bias, p.az_bias_deg))

    @app.get("/api/calibration/compare")
    async def calibration_compare(scans: int = 45) -> dict[str, Any]:
        """Same scenario, seed and params, run twice off-screen: calibration on vs off."""
        _need("calibration")
        if not 10 <= scans <= 200:
            raise HTTPException(422, "scans must be 10-200")
        e = hub.engine
        return await asyncio.to_thread(compare_calibration, e.scenario, e.seed, dict(e.user_params), scans)

    @app.post("/api/tracker")
    async def tracker_settings(body: dict[str, Any]) -> dict[str, Any]:
        """Switch association between GNN and JPDA live."""
        assoc = body.get("association")
        if assoc not in ("gnn", "jpda"):
            raise HTTPException(422, "association must be 'gnn' or 'jpda'")
        if assoc == "jpda":
            _need("jpda")
        async with hub.lock:
            hub.engine.tracker_config.association = assoc
            hub.engine.tracker.cfg.association = assoc
        return {"association": assoc}

    # ---------- upgrade 5: import and export ----------

    @app.post("/api/import")
    async def import_data(req: ImportRequest) -> dict[str, Any]:
        _need("import_export")
        try:
            build_source(req.plots_csv, req.adsb_csv, req.radar_lat, req.radar_lon,
                         req.range_sigma, req.az_sigma_deg, req.max_range)  # validate before switching
        except ImportFormatError as exc:
            raise HTTPException(422, str(exc)) from exc
        make = lambda: build_source(req.plots_csv, req.adsb_csv, req.radar_lat, req.radar_lon,  # noqa: E731
                                    req.range_sigma, req.az_sigma_deg, req.max_range)
        async with hub.lock:
            hub.replay = None
            hub.engine.load_import(make)
            hub.engine.export_origin = (req.radar_lat, req.radar_lon)
            hub.ring.clear()
        await hub.tick()
        src = hub.engine.sim
        return {"scenario": "imported", "scans": len(src.times), "adsb_reports": len(src.adsb),
                "data_source": "imported"}

    @app.get("/api/export/tracks.csv")
    async def export_tracks_csv() -> Response:
        _need("import_export")
        return Response(hub.engine.track_log.csv(), media_type="text/csv",
                        headers={"content-disposition": 'attachment; filename="orbitron_tracks.csv"'})

    @app.get("/api/export/tracks.geojson")
    async def export_tracks_geojson() -> JSONResponse:
        _need("import_export")
        lat0, lon0 = getattr(hub.engine, "export_origin", (None, None))
        return JSONResponse(hub.engine.track_log.geojson(lat0, lon0, getattr(hub.engine.sim, "data_source", "simulated")),
                            headers={"content-disposition": 'attachment; filename="orbitron_tracks.geojson"'})

    @app.get("/api/export/alerts.csv")
    async def export_alerts_csv() -> Response:
        _need("import_export")
        return Response(hub.engine.alert_book.csv(), media_type="text/csv",
                        headers={"content-disposition": 'attachment; filename="orbitron_alerts.csv"'})

    # ---------- upgrade 4: corridors and alert workflow ----------

    @app.post("/api/runway")
    async def runway(req: RunwayRequest) -> dict[str, Any]:
        _need("corridors")
        async with hub.lock:
            rw = hub.engine.set_runway(**req.model_dump(exclude_none=True))
            return {"runway": vars(rw), "zones": hub.engine.corridors()}

    @app.post("/api/alerts/{alert_id}/ack")
    async def ack_alert(alert_id: str) -> dict[str, Any]:
        _need("corridors")
        async with hub.lock:
            try:
                rec = hub.engine.alert_book.ack(alert_id, hub.engine.sim.t)
            except KeyError as exc:
                raise HTTPException(404, f"no active alert '{alert_id}'") from exc
        return vars(rec)

    @app.get("/api/alerts/log")
    async def alert_log() -> list[dict[str, Any]]:
        _need("corridors")
        return hub.engine.alert_book.log()

    @app.get("/api/alerts/log.csv")
    async def alert_log_csv() -> Response:
        _need("corridors")
        return Response(hub.engine.alert_book.csv(), media_type="text/csv",
                        headers={"content-disposition": 'attachment; filename="orbitron_alert_log.csv"'})

    @app.get("/api/recordings")
    async def recordings() -> list[dict[str, Any]]:
        _need("replay")
        return list_recordings()

    @app.post("/api/replay")
    async def replay(req: ReplayRequest) -> dict[str, Any]:
        _need("replay")
        if req.action == "load":
            if req.name in (None, "__buffer__"):
                frames = hub.ring.span()
                if not frames:
                    raise HTTPException(409, "the live buffer is empty")
                hub.replay = ReplayState("live buffer", frames)
                hub.replay.seek(len(frames) - 1)
            else:
                try:
                    header, frames = load_recording(req.name)
                except FileNotFoundError as exc:
                    raise HTTPException(404, f"no recording '{req.name}'") from exc
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                if not frames:
                    raise HTTPException(422, "recording has no frames")
                hub.replay = ReplayState(req.name, frames, header)
        elif req.action == "live":
            hub.replay = None
            hub.wake.set()
            await hub.broadcast_status()
            return _replay_status()
        else:
            rp = hub.replay
            if rp is None:
                raise HTTPException(409, "not in replay mode: load a recording first")
            if req.action == "play":
                if rp.index >= rp.total - 1:
                    rp.seek(0)
                rp.playing = True
            elif req.action == "pause":
                rp.playing = False
            elif req.action == "seek":
                if req.index is None:
                    raise HTTPException(422, "seek needs an index")
                rp.seek(req.index)
            elif req.action == "step":
                rp.playing = False
                rp.seek(rp.index + (req.delta if req.delta is not None else 1))
            elif req.action == "speed":
                if req.speed is None:
                    raise HTTPException(422, "speed needs a value")
                rp.speed = req.speed
        hub.wake.set()
        await hub.send_replay_frame()
        return _replay_status()

    @app.get("/api/replay/status")
    async def replay_status() -> dict[str, Any]:
        _need("replay")
        return _replay_status()

    @app.get("/api/replay/timeline")
    async def replay_timeline() -> dict[str, Any]:
        _need("replay")
        rp = hub.replay
        if rp is None:
            raise HTTPException(409, "not in replay mode")
        return {"name": rp.name, "total": rp.total, "index": rp.index, "ticks": rp.ticks(),
                "t": [json.loads(f)["t"] for f in (rp.frames[0], rp.frames[-1])]}

    @app.get("/api/replay/frame/{index}")
    async def replay_frame(index: int) -> JSONResponse:
        _need("replay")
        rp = hub.replay
        if rp is None:
            raise HTTPException(409, "not in replay mode")
        if not 0 <= index < rp.total:
            raise HTTPException(404, "index out of range")
        return JSONResponse(json.loads(rp.frames[index]))

    @app.post("/api/control")
    async def control(req: ControlRequest) -> dict[str, Any]:
        if req.action is None and req.speed is None:
            raise HTTPException(400, "give an action and/or a speed")
        if req.speed is not None:
            hub.speed = req.speed
        if req.action == "play":
            hub.running = True
        elif req.action == "pause":
            hub.running = False
        elif req.action == "reset":
            async with hub.lock:
                hub.engine.reset()
                hub.ring.clear()
            await hub.tick()
        elif req.action == "step":
            hub.running = False
            await hub.tick()
        hub.wake.set()
        await hub.broadcast_status()
        return {"running": hub.running, "speed": hub.speed}

    @app.post("/api/scenario")
    async def scenario(req: ScenarioRequest) -> dict[str, Any]:
        if req.name not in REGISTRY:
            raise HTTPException(404, f"unknown scenario '{req.name}'")
        params = req.params.model_dump(exclude_none=True) if req.params else {}
        did_reset = req.name != hub.engine.scenario or req.seed is not None
        async with hub.lock:
            try:
                if did_reset:
                    hub.engine.reset(req.name, req.seed, params)
                    hub.ring.clear()
                elif params:
                    hub.engine.set_params(**params)
            except (KeyError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
        if did_reset:
            await hub.tick()
        hub.wake.set()
        return {"scenario": hub.engine.scenario, "seed": hub.engine.seed, "params": hub.engine.sim.params.as_dict()}

    @app.post("/api/params")
    async def params(req: ParamsUpdate) -> dict[str, Any]:
        changes = req.model_dump(exclude_none=True)
        if not changes:
            raise HTTPException(400, "no parameters given")
        async with hub.lock:
            try:
                hub.engine.set_params(**changes)
            except (KeyError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
        return hub.engine.sim.params.as_dict()

    bench_state: dict[str, Any] = {"running": False, "done": 0, "total": 0, "error": None}

    def _load_results() -> dict[str, Any] | None:
        if not RESULTS_PATH.exists():
            return None
        return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))

    @app.get("/api/benchmark")
    async def benchmark() -> JSONResponse:
        res = _load_results()
        if res is None:
            raise HTTPException(404, "no benchmark yet: press Run benchmark or run `python -m orbitron.benchmark`")
        return JSONResponse(res)

    @app.get("/api/benchmark/scale")
    async def benchmark_scale() -> JSONResponse:
        _need("scale")
        if not SCALE_PATH.exists():
            raise HTTPException(404, "no scale benchmark yet: run `python -m orbitron.scale`")
        return JSONResponse(json.loads(SCALE_PATH.read_text(encoding="utf-8")))

    @app.get("/api/benchmark/status")
    async def benchmark_status() -> dict[str, Any]:
        return bench_state

    @app.post("/api/benchmark/run")
    async def benchmark_run(seeds: int = 20, scans: int = 60) -> dict[str, Any]:
        if bench_state["running"]:
            raise HTTPException(409, "benchmark already running")
        if not (2 <= seeds <= 50 and 20 <= scans <= 150):
            raise HTTPException(422, "seeds must be 2-50 and scans 20-150")
        bench_state.update(running=True, done=0, total=0, error=None)

        def progress(i: int, n: int) -> None:
            bench_state.update(done=i, total=n)

        async def job() -> None:
            try:
                res = await asyncio.to_thread(run_benchmark, seeds, scans, None, None, progress)
                save(res)
                RESULTS_PATH.with_name("benchmark_report.html").write_text(render_report(res), encoding="utf-8")
            except Exception as exc:  # report, never crash the server
                bench_state["error"] = repr(exc)
            finally:
                bench_state["running"] = False

        app.state.bench_task = asyncio.create_task(job())
        return bench_state

    @app.get("/api/report", response_class=HTMLResponse)
    async def report() -> HTMLResponse:
        res = _load_results()
        if res is None:
            raise HTTPException(404, "no benchmark yet")
        return HTMLResponse(render_report(res), headers={"content-disposition": 'inline; filename="orbitron_report.html"'})

    @app.websocket("/ws/stream")
    async def stream(ws: WebSocket) -> None:
        await ws.accept()
        hub.clients.add(ws)
        try:
            if hub.replay is not None:
                await ws.send_text(hub.replay.current_json())
            elif hub.last_json:
                await ws.send_text(hub.last_json)
            while True:
                await ws.receive_text()  # keep-alive pings from the client; content ignored
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    if FRONTEND_DIST.exists():
        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            target = (FRONTEND_DIST / path).resolve()
            if path and target.is_file() and FRONTEND_DIST in target.parents:
                return FileResponse(target)
            return FileResponse(FRONTEND_DIST / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        async def root() -> HTMLResponse:
            return HTMLResponse("<h1>Orbitron API</h1><p>Frontend not built yet. See /docs for the API.</p>")

    return app


app = create_app()
