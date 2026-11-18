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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .. import __version__
from ..benchmark import RESULTS_PATH, render_report, run_benchmark, save
from ..contracts import ControlRequest, ParamsUpdate, ScenarioRequest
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

    async def tick(self) -> None:
        async with self.lock:
            frame = self.engine.step()
            frame.running, frame.speed = self.running, self.speed
            self.last_json = frame.model_dump_json()
        await self.broadcast(self.last_json)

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
        if self.last_json is None:
            return
        data = json.loads(self.last_json)
        data["running"], data["speed"] = self.running, self.speed
        self.last_json = json.dumps(data)
        await self.broadcast(self.last_json)

    async def run(self) -> None:
        await self.tick()  # first frame immediately so new clients see something
        while True:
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
                "running": hub.running, "speed": hub.speed, "clients": len(hub.clients)}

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
            if hub.last_json:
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
