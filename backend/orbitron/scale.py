"""Upgrade 6: scalability benchmark. Milliseconds per scan vs number of targets, with and without pre-gating.

    python -m orbitron.scale [--scans 12]
Writes backend/scale_results.json. tracker_ms covers tracking, fusion and conflict detection for one scan.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np

from .engine import Engine
from .sim.scenarios import SCALE_SIZES
from .tracking import TrackerConfig

SCALE_PATH = Path(__file__).resolve().parents[1] / "scale_results.json"


def run_size(n: int, pregate: bool, scans: int, seed: int = 1) -> dict[str, Any]:
    e = Engine(f"scale_{n}", seed, tracker_config=TrackerConfig(pregate=pregate), loop=False)
    ms = []
    for _ in range(scans):
        f = e.step()
        ms.append(f.metrics.tracker_ms)
    steady = ms[3:] if len(ms) > 6 else ms  # skip start-up scans
    tracemalloc.start()
    e.step()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "targets": n, "pregate": pregate, "scans": scans,
        "tracker_ms_mean": round(float(np.mean(steady)), 1),
        "tracker_ms_p95": round(float(np.percentile(steady, 95)), 1),
        "scan_memory_mb": round(peak / 1e6, 1),
        "rmse_track_m": f.metrics.rmse_track_m, "id_swaps": f.metrics.id_swaps,
        "confirmed_tracks": f.metrics.confirmed_tracks,
    }


def run_scale(scans: int = 12, sizes=SCALE_SIZES) -> dict[str, Any]:
    t0 = time.perf_counter()
    rows = [run_size(n, pg, scans) for n in sizes for pg in (True, False)]
    return {"generated": dt.datetime.now().isoformat(timespec="seconds"), "scan_period_s": 2.0,
            "budget_ms": 2000.0, "rows": rows, "runtime_s": round(time.perf_counter() - t0, 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scans", type=int, default=12)
    res = run_scale(ap.parse_args().scans)
    SCALE_PATH.write_text(json.dumps(res, indent=1), encoding="utf-8")
    for r in res["rows"]:
        print(f"{r['targets']:4d} targets pregate={r['pregate']!s:5}: {r['tracker_ms_mean']:8.1f} ms mean, "
              f"{r['tracker_ms_p95']:8.1f} ms p95, {r['scan_memory_mb']} MB, RMSE {r['rmse_track_m']}, swaps {r['id_swaps']}")
    print(f"saved {SCALE_PATH} in {res['runtime_s']} s")


if __name__ == "__main__":
    main()
