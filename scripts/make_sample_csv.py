"""Write samples/sample_from_simulator.csv (plots) and samples/sample_from_simulator_adsb.csv.

These come from the SIMULATOR (crossing scenario, seed 7), named so they are never mistaken for real data.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from orbitron.importer import adsb_csv_from_steps, plots_csv_from_steps  # noqa: E402
from orbitron.sim import Simulator  # noqa: E402

sim = Simulator("crossing", 7)
steps = [sim.step() for _ in range(45)]
out = ROOT / "samples"
out.mkdir(exist_ok=True)
(out / "sample_from_simulator.csv").write_text(plots_csv_from_steps(steps), encoding="utf-8")
(out / "sample_from_simulator_adsb.csv").write_text(adsb_csv_from_steps(steps), encoding="utf-8")
print("wrote", out)
