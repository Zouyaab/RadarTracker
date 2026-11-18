"""Create the backup-demo recordings from fixed seeds (no server needed).

    python scripts/make_demo_recordings.py

Writes recordings/<name>.jsonl.gz and copies them to frontend/public/recordings/ with an index.json,
so the built frontend can play them even when the backend is stopped.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from orbitron.engine import Engine  # noqa: E402
from orbitron.recorder import RECORDINGS_DIR, list_recordings, save_recording  # noqa: E402

DEMOS = [
    # (recording name, scenario, seed, scans)
    ("demo_crossing", "crossing", 7, 60),
    ("demo_dark_glider_conflict", "dark_glider_conflict", 7, 60),
    ("demo_drone_incursion", "drone_incursion", 7, 75),
]
PUBLIC = ROOT / "frontend" / "public" / "recordings"


def make(name: str, scenario: str, seed: int, scans: int) -> Path:
    engine = Engine(scenario, seed, loop=False)
    frames = [engine.step().model_dump_json() for _ in range(scans)]
    return save_recording(frames, name)


def publish() -> None:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for old in PUBLIC.glob("*.jsonl.gz"):
        old.unlink()
    index = []
    for header in list_recordings():
        src = RECORDINGS_DIR / f"{header['name']}.jsonl.gz"
        shutil.copy2(src, PUBLIC / src.name)
        index.append({k: header[k] for k in ("name", "scenario", "seed", "n_frames", "t_end", "size_kb")}
                     | {"file": f"recordings/{src.name}"})
    (PUBLIC / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")


def main() -> None:
    for name, scenario, seed, scans in DEMOS:
        path = make(name, scenario, seed, scans)
        print(f"{path.name}: {scans} scans, {path.stat().st_size / 1024:.0f} kB")
    publish()
    print(f"copied to {PUBLIC} with index.json")


if __name__ == "__main__":
    main()
