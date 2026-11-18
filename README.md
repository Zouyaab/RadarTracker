# Orbitron: airfield radar tracking console

Orbitron turns noisy primary-radar plots into clean, identified tracks, finds aircraft that carry no
transponder (**DARK** targets), catches ADS-B spoofing, and warns when two aircraft are predicted to
get too close. Every number on screen is measured live against simulated ground truth, with the seed shown.

**Problem statement:** Radar Target Tracking (SKYBER 2026, space, flight and communications track).

## Quick start

Prerequisites: Python 3.11+ and Node.js 20+ (Node is only needed to build the UI once).

```bash
python -m pip install -r backend/requirements.txt
python run.py
```

`run.py` builds the UI the first time (`npm install` + `npm run build`), then serves everything from one
process at **http://localhost:8000** and opens the browser. It runs fully offline after install.

| Command | What it does |
|---|---|
| `python run.py` | Build if needed, serve UI + API on :8000, open the browser |
| `python run.py --dev` | Backend on :8000 + Vite hot-reload UI on :5173 |
| `python run.py --test` | All backend (pytest) and frontend (vitest) tests |
| `python run.py --bench` | Monte Carlo benchmark, writes `backend/benchmark_results.json` and `benchmark_report.html` |
| `python run.py --backup` | **No backend**: serves the built UI on :8080 to play the committed demo recordings (backup demo) |
| `python run.py --test --e2e` | Also runs the Playwright browser tests (uses the installed Microsoft Edge) |
| `cd backend && python -m orbitron.scale` | Scalability benchmark (writes `backend/scale_results.json`) |
| `python scripts/make_demo_recordings.py` | Re-create the three demo recordings from fixed seeds |

Frontend only, no Python: `cd frontend && set VITE_MOCK=1 && npm run dev` (macOS/Linux: `VITE_MOCK=1 npm run dev`).

**Windows note:** on machines with Application Control policies, packages inside a project venv on another
drive can be blocked. Install to the user site instead (`python -m pip install --user -r backend/requirements.txt`).
The frontend uses Rollup's WebAssembly build (see `overrides` in `frontend/package.json`) for the same reason.

## How it works

```
Simulator ──► radar plots (polar noise, missed detections, clutter, bird flock)
    └───────► ADS-B reports (cooperative aircraft only; dropout and spoofing)
Tracker:   predict → chi-square gate → Hungarian assignment → 4-of-6 confirm / 3-miss delete
           3-model IMM per track: straight (CV), coordinated turn (EKF), manoeuvre (CV high noise)
Fusion:    ADS-B ↔ track matching → COOPERATIVE / DARK / unknown; spoof and ghost detection; zones
Conflict:  closest point of approach + Monte Carlo probability → advisory / caution / warning
Metrics:   Hungarian track-to-truth assignment → RMSE, ID swaps, false tracks, losses, dark recall
Engine ──► FastAPI WebSocket /ws/stream (one Frame per scan) ──► React + Canvas console
```

| Part | File | Key idea |
|---|---|---|
| Kalman filter | `backend/orbitron/tracking/kalman.py` | CV model, polar-to-Cartesian R = J diag(σr², σa²) Jᵀ, Joseph update |
| IMM | `backend/orbitron/tracking/imm.py` | 3 models on a shared [x, y, vx, vy, ω] state; CT is an EKF |
| Association | `backend/orbitron/tracking/association.py` | Mahalanobis gate χ²₀.₉₉(2) = 9.21, Hungarian (global, not greedy) |
| Track manager | `backend/orbitron/tracking/tracker.py` | 2-stage association, M-of-N, physical speed limit, slow-mover flag |
| ADS-B fusion | `backend/orbitron/fusion/adsb_fusion.py` | Checks ADS-B against the **raw radar plot**, windowed χ²(6) spoof test |
| Conflict | `backend/orbitron/conflict/` | tcpa = −(dr·dv)/‖dv‖², 300-sample Monte Carlo P(miss < 500 m), hysteresis |
| Metrics | `backend/orbitron/metrics/evaluator.py` | Scoring against truth, cumulative and rolling 50 scans |
| Baseline | `backend/orbitron/baselines.py` | Greedy nearest neighbour + alpha-beta, for honest comparison |
| Benchmark | `backend/orbitron/benchmark.py` | 5 scenarios × 20 seeds × 3 trackers, 95% confidence intervals |
| API | `backend/orbitron/api/app.py` | One asyncio loop broadcasts to all clients; REST controls |
| Console | `frontend/src/` | Canvas PPI scope at 60 fps, Zustand store, Recharts |

## Measured results

From `python run.py --bench` (seeds 0–19, 60 scans = 120 s per run, identical plots for every method).
Re-run it to reproduce; the numbers below are copied from that run's output.

| | Raw plots | NN + alpha-beta | Orbitron |
|---|---|---|---|
| Position RMSE, mean over 5 scenarios | 78.4 m | 65.3 m | **38.8 m** |
| ID swaps, total over 100 runs | n/a | 94 | **1** |
| False tracks per 100 scans | n/a | 1.03 | **0.05** |
| Dark targets found | n/a | n/a | **100%** in every scenario |
| Conflict warning before closest approach | n/a | 26.5–29.0 s | 25.0–27.3 s, warned in 60/60 runs |

Other measured checks from the test suite (`python run.py --test`):

* Filter consistency: mean NEES 3.91 over 200 Monte Carlo runs, inside the 95% bounds [3.62, 4.40].
* Circling glider: IMM 54 m vs single-model CV 99 m RMSE (10 seeds).
* ADS-B spoof flagged on 20/20 seeds, 2–16 s after the drift starts; the spoofed track stays on its radar truth.
* ADS-B fusion lowers track RMSE from 38.8 m (radar only) to 30.1 m (20 seeds, crossing scenario).
* Zero false conflict warnings in heavy clutter over 20 seeds × 60 scans.

## Upgrades (each behind a feature flag, all ON)

Switch any off with an environment variable, e.g. `ORBITRON_FEATURES="calibration=0,scale=0"`. `GET /api/features` shows the state.

| Upgrade | Flag | What it does | Measured |
|---|---|---|---|
| 1. Record, replay, scrub | `replay` | Last 2000 frames buffered; save/load `recordings/*.jsonl.gz`; timeline with red/amber alert ticks, ←/→ step, prev/next alert; backup demos play **in the browser with no backend** (`python run.py --backup`) | 100 recorded scans replay identical; recordings 224–336 kB |
| 2. ADS-B radar calibration | `calibration` | Estimates radar range/azimuth bias from ADS-B vs raw plots, rejects outliers, quarantines spoofed aircraft, corrects every plot after 20 pairs | 60 m / 1.0° injected: normal scenario at 120 s 20/20 seeds within 10%; at 60 s 15/20 (range), 19/20 (az) — see limits; dark-target RMSE 165.3 → 93.9 m |
| 3. Explain and track quality | `explain` | `tracks[].quality` (0–100, GOOD/FAIR/POOR) and `tracks[].explain`, `alerts[].explain`; Why? drawer; 99% gate ellipse with green/red candidate plots | mean quality 80.2 at Pd 0.3 vs 93.1 at Pd 0.9 (20 seeds) |
| 4. Corridors and alert workflow | `corridors` | 3 km × 600 m approach corridors at both runway ends + circuit area; NEW/ACKNOWLEDGED/CLEARED with re-escalation; alert log CSV; WebAudio beeps; what-if CPA and ruler tools | dark track in a corridor warns within 2 scans; no duplicate alerts over 100 scans |
| 5. Import and export | `import_export` | `POST /api/import` plots/ADS-B CSV (lat/lon converted), IMPORTED DATA badge, consistency metrics; SBS-1/OpenSky converter; tracks CSV/GeoJSON, alerts CSV | simulate → export → import gives identical tracks (0.000 m) |
| 6. Scalability | `scale` | `scale_10…scale_500`; KD-tree pre-gating (identical results); `GET /api/benchmark/scale` and chart | 200 targets 0.9–1.6 s/scan (inside the 2 s budget); 500 targets 4.6 s with pre-gating vs 10.6 s without (not real time) |

## Scenarios

`normal`, `crossing` (two aircraft at 30°, true closest approach 150 m at t = 60 s), `heavy_clutter`,
`dark_glider_conflict` (glider with no transponder passes 200 m from an aircraft at t = 60 s),
`drone_incursion` (dark drone enters the runway zone), `adsb_spoof`, `stress`, `swarm` (40 targets),
`busy_terminal` (8 ADS-B aircraft, used for calibration), `scale_10` … `scale_500`.

## API

* `WS /ws/stream`: one Frame per scan (schema: `docs/CONTRACT.md`, `backend/orbitron/contracts.py`, `frontend/src/types.ts`)
* `GET /api/health`, `GET /api/scenarios`, `GET /api/frame`, `GET /api/events`
* `POST /api/control` `{action: play|pause|reset|step, speed}`
* `POST /api/scenario` `{name, seed, params}`; `POST /api/params` `{range_sigma, az_sigma_deg, pd, clutter_rate, adsb_enabled, adsb_spoof, adsb_dropout}`
* `GET /api/benchmark`, `POST /api/benchmark/run`, `GET /api/benchmark/status`, `GET /api/report` (self-contained HTML)

## Keyboard

`Space` play/pause · `S` step · `R` reset · `T` ground truth · `E` uncertainty ellipses · `C` controls · `1/2/3` speed 1x/2x/4x · `Esc` clear selection

## Parameters (defaults)

Radar range 15 km, scan 2 s, range σ 30 m, azimuth σ 0.5°, Pd 0.9, clutter 6 per scan (Poisson, uniform over
the disc). ADS-B 1 Hz, σ 10 m. Separation minimum 500 m, conflict horizon 120 s. All tracker settings are in
`TrackerConfig` (`backend/orbitron/tracking/tracker.py`).

## Known limitations

See `docs/SUMMARY.md`. In short: 2-D only, one radar, plots time-stamped at the end of the scan, simulated data,
GNN association (not JPDA/MHT), hovering or very slow objects are excluded from conflict alerts (still from zone
alerts), and in heavy clutter Orbitron drops slightly more real tracks than the baseline (1.95 vs 1.45 per run).
