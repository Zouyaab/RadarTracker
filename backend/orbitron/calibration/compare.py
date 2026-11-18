"""Run one scenario twice (calibration on vs off) and compare dark-target error."""
from __future__ import annotations

from typing import Any

from .. import features


def compare_calibration(scenario: str, seed: int, params: dict[str, Any], scans: int) -> dict[str, Any]:
    from ..engine import Engine  # local import avoids a cycle

    out: dict[str, Any] = {"scenario": scenario, "seed": seed, "scans": scans, "params": params}
    saved = features.FEATURES.get("calibration", False)
    features.FEATURES["calibration"] = True
    try:
        for label, on in (("off", False), ("on", True)):
            e = Engine(scenario, seed, params, loop=False)
            e.set_calibration(on, reset=True)
            for _ in range(scans):
                f = e.step()
            out[label] = {
                "dark_rmse_m": f.metrics.dark_rmse_m,
                "rmse_track_m": f.metrics.rmse_track_m,
                "estimate": e.calibration.state((e.sim.params.range_bias, e.sim.params.az_bias_deg)),
            }
    finally:
        features.FEATURES["calibration"] = saved
    a, b = out["off"]["dark_rmse_m"], out["on"]["dark_rmse_m"]
    out["dark_improvement_pct"] = round(100.0 * (1 - b / a), 1) if a and b else None
    return out
