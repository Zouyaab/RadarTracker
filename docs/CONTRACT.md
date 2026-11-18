# Data contract

The only thing backend and frontend share. Source of truth: `backend/orbitron/contracts.py` (Pydantic v2),
mirrored in `frontend/src/types.ts`. A real frame is saved in `docs/example_frame.json` by the API tests.

Units: metres, seconds, m/s. x east, y north, radar at the origin. Azimuth and heading in degrees clockwise from north.

## Frame (one per radar scan, sent on `WS /ws/stream`)

| Field | Type | Notes |
|---|---|---|
| `t`, `scan` | float, int | Simulation time and scan counter |
| `scenario`, `seed` | str, int | Shown in the UI so every run is reproducible |
| `running`, `speed` | bool, float | Play state and speed multiplier |
| `params` | Params | Current sensor settings |
| `plots` | Plot[] | `{id, x, y, range, az, kind}`; `kind` is `target` or `clutter` (debug mode) |
| `adsb` | Adsb[] | `{icao, x, y, vx, vy}`, latest report per aircraft |
| `tracks` | Track[] | See below |
| `truth` | Truth[] | `{id, kind (glider, light, drone, bird), x, y, vx, vy, cooperative}` |
| `alerts` | Alert[] | `{id, level (advisory, caution, warning), kind (conflict, zone, adsb_mismatch), a, b, cpa_m, tcpa_s, prob, x, y, message}` |
| `zones` | Zone[] | `{id, type, polygon [[x, y], ...]}` |
| `metrics` | Metrics | Cumulative values plus `window` (same fields over the last 50 scans) |

### Track

`{id, status (tentative, confirmed, coasting), klass (cooperative, dark, clutter_suspect, unknown), icao | null,
x, y, vx, vy, speed, heading, turn_rate_dps, pos_cov [[2x2]], mode_probs {cv, ct, mnv}, age,
history [[x, y]] (last 30), predicted [[x, y]] (next 60 s every 5 s), flags {adsb_mismatch, restricted_zone}}`

### Metrics

`{rmse_raw_m, rmse_track_m, improvement_pct, detection_rate, false_tracks, id_swaps, track_losses,
dark_detected, dark_total, dark_delay_s, tracker_ms, confirmed_tracks, scans, window {...same fields}}`

## Additive fields from the upgrades (all optional; older frames stay valid)

| Field | Upgrade | Notes |
|---|---|---|
| `mode` (`live` / `replay`), `replay {name, index, total, playing, speed}` | 1 | Replayed frames are byte-identical to the recorded ones apart from `mode`, `replay`, `running`, `speed` |
| `calibration {enabled, applied, pairs, range_bias_m, az_bias_deg, *_stderr, converged, converged_at_s, rejected, quarantined, injected}` | 2 | `injected` is simulated ground truth (UI shows it only with Show truth) |
| `params.range_bias`, `params.az_bias_deg`, `metrics.dark_rmse_m` | 2 | |
| `tracks[].quality {score, level, hit_ratio, nis_mean, nis_bounds, sigma_m, age_s, …}` | 3 | |
| `tracks[].explain {last_plot_id, d2, gate, gate_center, gate_cov, candidates[], adsb_sigma, adsb_near, reasons[]}` | 3 | Every number in `reasons` comes from these fields |
| `alerts[].explain {reason, cpa_m, tcpa_s, prob, separation_m, samples, rule}` | 3 | |
| `alerts[].state` (`NEW` / `ACKNOWLEDGED`), zones of `type: corridor` | 4 | |
| `data_source` (`simulated` / `imported`), `consistency {mean_nis, mean_track_lifetime_s, fragmented_tracks, …}` | 5 | |

## Upgrade endpoints

`GET /api/features` · `POST /api/record {action: start|stop|save|clear, name}` · `GET /api/recordings` ·
`POST /api/replay {action: load|play|pause|seek|step|speed|live, name, index, delta, speed}` (`name: "__buffer__"` replays the live buffer) ·
`GET /api/replay/status|timeline|frame/{i}` · `POST /api/calibration {enabled, reset}` · `GET /api/calibration/compare?scans=` ·
`POST /api/runway {x, y, heading_deg, length_m}` · `POST /api/alerts/{id}/ack` · `GET /api/alerts/log`, `/api/alerts/log.csv` ·
`POST /api/import {plots_csv, adsb_csv, radar_lat, radar_lon, range_sigma, az_sigma_deg}` (422 with a readable message on bad CSV) ·
`GET /api/export/tracks.csv`, `/api/export/tracks.geojson`, `/api/export/alerts.csv` · `GET /api/benchmark/scale`.
A switched-off feature returns 404 on its endpoints.

## REST

| Endpoint | Body | Result |
|---|---|---|
| `GET /api/health` | | status, scenario, seed, t, running, speed, clients |
| `GET /api/scenarios` | | `[{name, title, description}]` |
| `GET /api/frame` | | latest Frame |
| `GET /api/events` | | alert history (level changes) |
| `POST /api/control` | `{action?: play\|pause\|reset\|step, speed?: 0.25–16}` | `{running, speed}`; 400 if empty, 422 if invalid |
| `POST /api/scenario` | `{name, seed?, params?}` | new scenario (404 unknown name) |
| `POST /api/params` | any of `range_sigma, az_sigma_deg, pd, clutter_rate, adsb_enabled, adsb_spoof, adsb_dropout` | applied from the next scan |
| `GET /api/benchmark` | | saved benchmark JSON (404 if none) |
| `POST /api/benchmark/run?seeds=20&scans=60` | | starts a background run (409 if running) |
| `GET /api/benchmark/status` | | `{running, done, total, error}` |
| `GET /api/report` | | self-contained HTML report, no external URLs |
