# Orbitron: one-page summary

**Team:** [Name A], [Name B], [Name C], [Name D] · **Problem statement:** Radar Target Tracking · **Track:** Space, flight and communications

## Problem

Small airfields share their airspace with gliders, ultralights and drones that usually carry no ADS-B
transponder. Primary radar is the only sensor that sees them, but it reports noisy dots mixed with false
returns from birds and ground clutter. Simple trackers then produce ghost tracks, drop real aircraft, and swap
identities when two aircraft cross, so the conflict alert points at the wrong target and controllers stop
trusting the screen. ADS-B itself can also be spoofed or faulty.

## Approach

Orbitron is a live radar console built on a hand-written tracking pipeline:

1. **Tracking:** a three-model IMM per track (straight flight, coordinated turn as an extended Kalman filter,
   erratic manoeuvre), Mahalanobis gating at the 99% chi-square value, global Hungarian assignment, 4-of-6
   confirmation and 3-miss deletion.
2. **Identification:** ADS-B reports are matched to radar tracks; tracks without a match are labelled
   **DARK**. ADS-B is checked against the raw radar plot before it is trusted, so a slowly drifting spoof
   cannot drag the track, and a windowed chi-square test raises a spoofing alert.
3. **Safety:** for every pair of tracks, closest approach plus a Monte Carlo probability of passing within
   500 m gives advisory, caution and warning levels with hysteresis. Dark targets entering the runway zone
   raise a zone warning.
4. **Proof:** all data is simulated with known ground truth and a visible seed. A benchmark runs 5 scenarios ×
   20 seeds against a nearest-neighbour + alpha-beta baseline and reports 95% confidence intervals.

**Measured result** (benchmark, seeds 0–19): position error 38.8 m vs 65.3 m for the baseline and 78.4 m raw;
1 ID swap vs 94; 0.05 vs 1.03 false tracks per 100 scans; every dark target found; conflict warnings 25–27 s
before closest approach in all 60 conflict runs.

## What was reused

Open-source libraries only, no tracking libraries: NumPy and SciPy (`linear_sum_assignment`, `chi2`, `t`),
FastAPI, Uvicorn, Pydantic, pytest and httpx on the backend; React, TypeScript, Vite, Tailwind CSS, Zustand,
Recharts, lucide-react, @fontsource (Inter, JetBrains Mono) and Vitest on the frontend. The Kalman filter, IMM,
association, track management, fusion, conflict detection, metrics and simulator were written for this project.

## AI tools used

* **Claude (Anthropic), via Claude Code:** generated most of the code, tests and documentation from our design
  doc, ran the tests and the benchmark, and diagnosed problems the tests exposed: CV lag on turning targets
  (fixed with the IMM), spoofed ADS-B dragging tracks (fixed by checking against the raw radar plot), and
  false tracks under heavy noise (fixed by moving from 3-of-5 to 4-of-6 confirmation, chosen from benchmark data).
* **[Add any other AI tool the team used, and what for.]**

The team reviewed the code, ran every test and the benchmark, and can explain each part.

## Who did what

| Member | Contribution |
|---|---|
| [Name A] | [e.g. simulator and scenarios] |
| [Name B] | [e.g. tracker and IMM] |
| [Name C] | [e.g. console UI] |
| [Name D] | [e.g. API, metrics, benchmark, docs] |

## Known limitations

* 2-D only, one radar; plots are time-stamped at the end of each 2 s scan rather than when the beam passes.
* Data is simulated (on purpose, to know the truth). A real deployment swaps the simulator for a plot reader
  and an ADS-B feed (for example an RTL-SDR running dump1090); the pipeline input format is the same.
* Global nearest neighbour association; JPDA or MHT would do better in dense clutter.
* Slow movers under 4.5 m/s (birds, hovering drones) are kept out of conflict alerts to avoid false alarms.
  They still trigger restricted-zone alerts.
* In the heavy-clutter scenario Orbitron loses slightly more real tracks than the baseline (1.95 vs 1.45 per
  120 s run), because it is stricter about what it confirms; it has no false tracks there versus 3.75 per 100 scans.
