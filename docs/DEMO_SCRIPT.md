# Orbitron 5-minute demo script

Before the pitch: `python run.py`, browser full screen (F11), Wi-Fi off, Benchmark tab already run once.
Say only the numbers that are on screen.

| Time | Do | Say |
|---|---|---|
| 0:00–0:40 | **Normal day**, speed 2x. Open Controls, turn **Ground truth** on for 10 s, then off. | "Gliders and drones near small airfields carry no transponder. Radar is the only sensor that sees them, and it gives noisy dots. With ground truth on, amber dots are false returns." |
| 0:40–1:30 | Point at the tracks and the **Proof in numbers** panel. | "Our tracker turns those dots into tracks. Raw error is on the left, ours on the right, measured against truth right now. Magenta diamonds are DARK: radar sees them, ADS-B doesn't." |
| 1:30–2:30 | Scenario **Crossing aircraft**, speed 2x. Turn ground truth on. | "Two aircraft cross 150 m apart. The IDs stay correct: look at ID swaps. The caution comes up about 35 s ahead and the warning about 26 s before closest approach." |
| 2:30–3:30 | Scenario **Dark glider conflict**. Click the red warning. | "A glider with no transponder is converging on a light aircraft. Clicking the warning zooms to it: 211 m in 27 s, 99% probability. The track panel shows the motion model the filter believes in." |
| 3:30–4:15 | Open **Controls**, hand the mouse to a judge: **Try to break it**, then **ADS-B spoofing** scenario. | "Everything is live and seeded, so you can try to break it. In the spoof scenario, the aircraft's ADS-B drifts away from where radar sees it, and we flag it within seconds." |
| 4:15–5:00 | **Benchmark** tab. | Read the headline sentence. "100 seeded runs against a classic nearest-neighbour tracker, with confidence intervals. It's a safety tool for airfields that can't afford secondary radar everywhere." |

## Optional segments with the upgrades (swap in if time allows)

| Show | Say |
|---|---|
| Click **Why?** on a DARK track; the gate ellipse appears on the scope | "Every decision is explained with its numbers: the plot was inside the 99% gate at d² 0.12, no ADS-B within 3.7 σ for 12 s, so DARK." |
| Controls → **Inject test bias (60 m, 1.0°)** on **Busy terminal airspace**, then **Measure before/after** | "A misaligned radar. ADS-B aircraft reveal the bias; it converges in about half a minute and dark-target error drops." Turn on Show truth to compare with the injected value. |
| **Dark glider conflict**: press **ACK** on the warning, then the **What-if** tool on two tracks | "Acknowledged alerts stop flashing but come back if they get worse. Operators can ask what-if for any pair." |
| Timeline → **Scrub back** to the warning | "Every scan is recorded; we can scrub back to the moment the warning fired." |
| Benchmark tab → scalability chart | "200 targets fit inside one 2-second scan on a laptop." |

## Backup plan

* **Backup demo with no backend:** `python run.py --backup` → open http://localhost:8080 → Load recording… →
  demo_dark_glider_conflict / demo_crossing / demo_drone_incursion. Works with Wi-Fi off and the server stopped.

* If the browser has issues: `GET /api/report` opens the self-contained HTML benchmark report offline.
* If the server dies: `python run.py --no-build` restarts in a few seconds; the UI reconnects by itself.
* Backup video: record the run-through above at 1920×1080 before the freeze.

## Likely questions

| Question | Answer |
|---|---|
| Why a Kalman filter? | It's optimal for linear motion with Gaussian noise, it's cheap, and its covariance drives our gating and the conflict probability. |
| Why an IMM? | A single straight-flight model lags a circling glider (99 m error). Adding a coordinated-turn model and a manoeuvre model brings it to 54 m. |
| How did you pick the noise and gate? | Radar sigmas are typical small-radar values. Process noise was checked with the NEES test (3.91, inside 3.62–4.40). The gate is the 99% chi-square value for 2 degrees of freedom, 9.21. |
| What happens when targets cross? | Assignment is global (Hungarian) with covariance-aware distances. The benchmark shows 1 ID swap in 100 runs vs 94 for nearest neighbour. |
| Why 4-of-6 and not 3-of-5? | The benchmark showed 3-of-5 confirms clutter chains under heavy noise (4.9 false tracks per 100 scans). 4-of-6 cut that to 0.3, at a cost of 2 s confirmation delay. |
| How do you stop ADS-B spoofing from fooling you? | We compare ADS-B with the raw radar plot, not with our fused estimate, and run a windowed chi-square test. Fusion only happens when both agree. |
| Is the data fake? | It's simulated on purpose so we know the truth and can measure error. The input format matches real plots and ADS-B. |
| Real-world deployment? | Replace the simulator with a plot reader; ADS-B from an RTL-SDR running dump1090 in SBS format. |
| Limits? | 2-D, one radar, GNN rather than JPDA/MHT, slow movers excluded from conflict alerts. |
