"""Feature flags for the upgrades. Each is switched on only once its tests pass.

Override at runtime with an environment variable, e.g.  ORBITRON_FEATURES="calibration=0,replay=1"
"""
from __future__ import annotations

import os

DEFAULTS: dict[str, bool] = {
    "replay": True,  # upgrade 1: tests pass (test_replay.py, recording.test.ts, e2e backup-replay)
    "calibration": True,  # upgrade 2: tests pass (test_calibration.py; spec 60 s target on 'normal' is an explicit xfail)
    "explain": True,  # upgrade 3: tests pass (test_explain.py, e2e explain.spec)
    "corridors": True,  # upgrade 4: tests pass (test_corridors.py, ops.test.ts)
    "import_export": True,  # upgrade 5: tests pass (test_import.py, test_convert.py)
    "scale": True,  # upgrade 6: tests pass (test_scale.py)
    "recovery": True,  # lost-target recovery (old ID back): tests pass (test_partials.py)
    "track_alerts": True,  # tests pass (test_partials.py)  # lost / recovered / manoeuvre / low-confidence alerts
    "jpda": True,  # tests pass (test_partials.py)  # JPDA association selectable from the UI/API (GNN stays the default)
}


def _load() -> dict[str, bool]:
    flags = dict(DEFAULTS)
    for item in os.environ.get("ORBITRON_FEATURES", "").split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            if k.strip() in flags:
                flags[k.strip()] = v.strip().lower() in ("1", "true", "on", "yes")
    return flags


FEATURES: dict[str, bool] = _load()


def enabled(name: str) -> bool:
    return FEATURES.get(name, False)
