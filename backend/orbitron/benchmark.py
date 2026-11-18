"""Monte Carlo benchmark: the same seeded scenarios through four methods, scored against truth.

Methods: raw plots; greedy nearest neighbour + alpha-beta (the usual first attempt);
Orbitron with a single constant-velocity Kalman filter; Orbitron in full (3-model IMM + ADS-B fusion).
Every method sees identical radar plots for a given (scenario, seed). Results are means with a
95% Student-t confidence interval. Run:  python -m orbitron.benchmark [--seeds 20] [--scans 60]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import t as student_t

from .baselines import AlphaBetaNN
from .conflict import ConflictMonitor
from .fusion import AdsbFusion
from .metrics import MetricsEvaluator
from .sim import Simulator
from .tracking import Measurement, Tracker, TrackerConfig, polar_measurement_cov

RESULTS_PATH = Path(__file__).resolve().parents[1] / "benchmark_results.json"
SCENARIOS = ["normal", "crossing", "heavy_clutter", "dark_glider_conflict", "stress"]
CONFLICT_SCENARIOS = {"crossing", "dark_glider_conflict", "stress"}  # truth 1 and 2 meet at t = 60 s
METHODS = [
    {"id": "raw", "label": "Raw plots", "description": "Radar plots as measured, no tracking"},
    {"id": "nn_ab", "label": "NN + alpha-beta", "description": "Greedy nearest neighbour, alpha-beta filter, 3-of-5"},
    {"id": "ours_cv", "label": "Orbitron (CV)", "description": "Kalman CV, chi-square gate, Hungarian, 3-of-5"},
    {"id": "ours_full", "label": "Orbitron (full)", "description": "3-model IMM + ADS-B fusion + spoof-safe checks"},
]
METRICS = [
    {"id": "rmse_m", "label": "Position RMSE", "unit": "m", "better": "lower"},
    {"id": "id_swaps", "label": "ID swaps per run", "unit": "", "better": "lower"},
    {"id": "false_tracks_per_100", "label": "False tracks per 100 scans", "unit": "", "better": "lower"},
    {"id": "track_losses", "label": "Track losses per run", "unit": "", "better": "lower"},
    {"id": "dark_recall", "label": "Dark targets found", "unit": "%", "better": "higher"},
    {"id": "warning_lead_s", "label": "Warning lead before closest approach", "unit": "s", "better": "higher"},
    {"id": "mota", "label": "MOTA", "unit": "", "better": "higher"},
    {"id": "idf1", "label": "IDF1", "unit": "", "better": "higher"},
]


def run_case(scenario: str, seed: int, method: str, scans: int) -> dict[str, Any]:
    """One seeded run of one method. Returns per-run scores."""
    sim = Simulator(scenario, seed)
    tracker: Any
    if method == "nn_ab":
        tracker = AlphaBetaNN()
    elif method == "ours_cv":
        tracker = Tracker(TrackerConfig(use_imm=False))
    else:
        tracker = Tracker()
    fusion = AdsbFusion() if method == "ours_full" else None
    monitor = ConflictMonitor(seed=seed)
    ev = MetricsEvaluator()
    first_warning: float | None = None
    m = None
    for _ in range(scans):
        s = sim.step()
        p = sim.params
        sa = math.radians(p.az_sigma_deg)
        meas = [Measurement(pl.x, pl.y, polar_measurement_cov(pl.range, math.radians(pl.az), p.range_sigma, sa), pl.id)
                for pl in s.plots]
        tracker.step(s.t, meas)
        if fusion is not None:
            fusion.coverage_m = p.max_range
            fusion.process(tracker, s.adsb, s.t, s.zones)
        alerts = monitor.process(tracker, s.t, s.scan)
        m = ev.update(s.t, s.truth, s.plots, list(tracker.tracks.values()), tracker.alive_ids(), 0.0)
        if first_warning is None and scenario in CONFLICT_SCENARIOS:
            inv = {v: k for k, v in ev.assignment.items()}
            for a in alerts:
                if a.kind == "conflict" and a.level == "warning" and {inv.get(a.a), inv.get(a.b)} == {1, 2}:
                    first_warning = s.t
                    break
    assert m is not None
    lead = (60.0 - first_warning) if first_warning is not None and first_warning <= 60.0 else None
    return {
        "scenario": scenario, "seed": seed, "method": method,
        "rmse_raw_m": m.rmse_raw_m, "rmse_m": m.rmse_track_m, "id_swaps": m.id_swaps,
        "false_tracks_per_100": 100.0 * m.false_tracks / m.scans, "track_losses": m.track_losses,
        "dark_recall": (100.0 * m.dark_detected / m.dark_total) if (fusion is not None and m.dark_total) else None,
        "mota": m.mota, "idf1": m.idf1,
        "warning_lead_s": lead, "warned": first_warning is not None and first_warning <= 60.0,
        "conflict_case": scenario in CONFLICT_SCENARIOS,
    }


def _ci(values: list[float]) -> dict[str, Any]:
    v = np.array([x for x in values if x is not None], dtype=float)
    if len(v) == 0:
        return {"mean": None, "ci": None, "n": 0}
    if len(v) == 1:
        return {"mean": float(v[0]), "ci": None, "n": 1}
    half = float(student_t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)))
    return {"mean": float(v.mean()), "ci": half, "n": int(len(v))}


def aggregate(runs: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for sc in sorted({r["scenario"] for r in runs}, key=SCENARIOS.index):
        out[sc] = {}
        rs = [r for r in runs if r["scenario"] == sc]
        ours = [r for r in rs if r["method"] == "ours_full"]
        out[sc]["raw"] = {"rmse_m": _ci([r["rmse_raw_m"] for r in ours])}
        for meth in ("nn_ab", "ours_cv", "ours_full"):
            mr = [r for r in rs if r["method"] == meth]
            entry = {k["id"]: _ci([r[k["id"]] for r in mr]) for k in METRICS}
            if mr and mr[0]["conflict_case"]:
                entry["warned_runs"] = {"mean": float(sum(r["warned"] for r in mr)), "ci": None, "n": len(mr)}
            out[sc][meth] = entry
    return out


def _pooled(runs: list[dict[str, Any]], method: str, key: str) -> float | None:
    v = [r[key] for r in runs if r["method"] == method and r[key] is not None]
    return float(np.mean(v)) if v else None


def headline(runs: list[dict[str, Any]], n_seeds: int, scenarios: list[str]) -> str:
    """One sentence generated from the measured numbers (never typed by hand)."""
    ab = _pooled(runs, "nn_ab", "rmse_m")
    full = _pooled(runs, "ours_full", "rmse_m")
    raw = float(np.mean([r["rmse_raw_m"] for r in runs if r["method"] == "ours_full"]))
    sw_ab = sum(r["id_swaps"] for r in runs if r["method"] == "nn_ab")
    sw_full = sum(r["id_swaps"] for r in runs if r["method"] == "ours_full")
    ft_ab = _pooled(runs, "nn_ab", "false_tracks_per_100")
    ft_full = _pooled(runs, "ours_full", "false_tracks_per_100")
    parts = [f"Over {len(scenarios)} scenarios x {n_seeds} seeds, Orbitron's position error is {full:.1f} m "
             f"vs {ab:.1f} m for nearest-neighbour + alpha-beta ({100 * (1 - full / ab):.0f}% lower) and {raw:.1f} m raw"]
    parts.append(f"ID swaps {sw_full} vs {sw_ab}")
    if ft_ab is not None and ft_full is not None:
        parts.append(f"false tracks {ft_full:.2f} vs {ft_ab:.2f} per 100 scans")
    return "; ".join(parts) + "."


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5,
                             cwd=Path(__file__).resolve().parents[2])
        return out.stdout.strip() or None
    except Exception:
        return None


def run_benchmark(
    seeds: int = 20,
    scans: int = 60,
    scenarios: list[str] | None = None,
    workers: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    scenarios = scenarios or SCENARIOS
    cases = [(sc, sd, mt, scans) for sc in scenarios for sd in range(seeds) for mt in ("nn_ab", "ours_cv", "ours_full")]
    t0 = time.perf_counter()
    runs: list[dict[str, Any]] = []
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_case, *c) for c in cases]
        for i, fut in enumerate(as_completed(futures), 1):
            runs.append(fut.result())
            if progress:
                progress(i, len(cases))
    results = {
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "seeds": list(range(seeds)),
        "scans_per_run": scans,
        "scan_period_s": 2.0,
        "scenarios": scenarios,
        "methods": METHODS,
        "metrics": METRICS,
        "results": aggregate(runs),
        "headline": headline(runs, seeds, scenarios),
        "runtime_s": round(time.perf_counter() - t0, 1),
        "workers": workers,
    }
    return results


def save(results: dict[str, Any], path: Path = RESULTS_PATH) -> Path:
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    return path


# ---------- self-contained HTML report (no external URLs, opens offline) ----------

_COLORS = {"raw": "#8b9ab3", "nn_ab": "#ffb020", "ours_cv": "#2fd4ff", "ours_full": "#3df58f"}


def _bar_chart(results: dict[str, Any], metric: str, title: str, unit: str, methods: list[str]) -> str:
    scen = results["scenarios"]
    vals = [[(results["results"][s].get(m, {}).get(metric) or {}).get("mean") for m in methods] for s in scen]
    vmax = max([v for row in vals for v in row if v is not None] + [1e-9]) * 1.15
    W, H, left, bottom = 760, 260, 50, 40
    gw = (W - left - 10) / len(scen)
    bw = gw * 0.8 / len(methods)
    parts = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{html.escape(title)}">']
    for k in range(5):
        y = 10 + (H - bottom - 10) * k / 4
        val = vmax * (1 - k / 4)
        parts.append(f'<line x1="{left}" x2="{W - 10}" y1="{y:.1f}" y2="{y:.1f}" stroke="#1d3863" stroke-width="1"/>')
        parts.append(f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end" font-size="10" fill="#8b9ab3">{val:.1f}</text>')
    for i, s in enumerate(scen):
        gx = left + i * gw + gw * 0.1
        for j, m in enumerate(methods):
            v = vals[i][j]
            if v is None:
                continue
            h = (H - bottom - 10) * v / vmax
            x = gx + j * bw
            parts.append(f'<rect x="{x:.1f}" y="{H - bottom - h:.1f}" width="{bw - 2:.1f}" height="{h:.1f}" fill="{_COLORS[m]}">'
                         f'<title>{m}: {v:.2f}{unit}</title></rect>')
        parts.append(f'<text x="{left + i * gw + gw / 2:.1f}" y="{H - bottom + 16}" text-anchor="middle" font-size="11" '
                     f'fill="#cbd5e1">{html.escape(s)}</text>')
    parts.append("</svg>")
    return f"<h3>{html.escape(title)}{f' ({unit})' if unit else ''}</h3>" + "".join(parts)


def render_report(results: dict[str, Any]) -> str:
    methods = [m["id"] for m in results["methods"]]
    labels = {m["id"]: m["label"] for m in results["methods"]}
    rows = []
    for s in results["scenarios"]:
        for m in methods:
            r = results["results"][s].get(m, {})
            cells = []
            for k in results["metrics"]:
                c = r.get(k["id"])
                if not c or c["mean"] is None:
                    cells.append("<td>--</td>")
                else:
                    ci = f" ± {c['ci']:.2f}" if c["ci"] is not None else ""
                    cells.append(f"<td>{c['mean']:.2f}{ci}</td>")
            rows.append(f"<tr><td>{html.escape(s)}</td><td style='color:{_COLORS[m]}'>{html.escape(labels[m])}</td>{''.join(cells)}</tr>")
    head = "".join(f"<th>{html.escape(k['label'])}{f' ({k['unit']})' if k['unit'] else ''}</th>" for k in results["metrics"])
    legend = " ".join(f"<span style='color:{_COLORS[m]}'>■ {html.escape(labels[m])}</span>" for m in methods)
    charts = (
        _bar_chart(results, "rmse_m", "Position RMSE, lower is better", "m", methods)
        + _bar_chart(results, "id_swaps", "ID swaps per run, lower is better", "", methods[1:])
        + _bar_chart(results, "false_tracks_per_100", "False tracks per 100 scans, lower is better", "", methods[1:])
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Orbitron benchmark report</title>
<style>body{{background:#040a14;color:#e2e8f0;font-family:system-ui,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px}}
h1{{letter-spacing:.2em}} h3{{margin-top:28px;color:#cbd5e1}} table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #1d3863;padding:5px 7px;text-align:left}} th{{background:#0a1729;font-weight:600}}
.head{{border:1px solid #3df58f55;background:#3df58f12;padding:12px 14px;border-radius:8px;font-size:15px}}
.meta{{color:#8b9ab3;font-size:12px}}</style></head><body>
<h1>ORBITRON</h1><p class="meta">Benchmark report · generated {html.escape(results['generated'])} · commit {html.escape(str(results['git_commit']))}
 · seeds 0–{len(results['seeds']) - 1} · {results['scans_per_run']} scans per run ({results['scans_per_run'] * results['scan_period_s']:.0f} s)
 · runtime {results['runtime_s']} s · SIMULATED DATA with known ground truth</p>
<p class="head">{html.escape(results['headline'])}</p>
<p>{legend}</p>{charts}
<h3>All results (mean ± 95% confidence interval)</h3>
<table><thead><tr><th>Scenario</th><th>Method</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<p class="meta">Methods: {' · '.join(html.escape(m['label'] + ': ' + m['description']) for m in results['methods'])}.
Warning lead time is measured on scenarios where two targets truly pass within the separation minimum at t = 60 s.</p>
</body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Orbitron Monte Carlo benchmark")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--scans", type=int, default=60)
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()

    def prog(i: int, n: int) -> None:
        if i % 20 == 0 or i == n:
            print(f"  {i}/{n} runs", flush=True)

    res = run_benchmark(args.seeds, args.scans, workers=args.workers, progress=prog)
    path = save(res)
    report = path.with_name("benchmark_report.html")
    report.write_text(render_report(res), encoding="utf-8")
    print(res["headline"])
    print(f"saved {path} and {report} in {res['runtime_s']} s")


if __name__ == "__main__":
    main()
