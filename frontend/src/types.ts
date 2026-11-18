// Mirror of backend/orbitron/contracts.py. One Frame per radar scan.
// Units: metres, seconds, m/s; x east, y north, radar at origin; angles in degrees clockwise from north.

export type TrackStatus = "tentative" | "confirmed" | "coasting";
export type TrackClass = "cooperative" | "dark" | "clutter_suspect" | "unknown";
export type AlertLevel = "advisory" | "caution" | "warning";
export type AlertKind = "conflict" | "zone" | "adsb_mismatch" | "track_lost" | "track_recovered" | "manoeuvre" | "low_confidence" | "system";
export type TruthKind = "glider" | "light" | "drone" | "bird";

export interface Plot {
  id: number;
  x: number;
  y: number;
  range: number;
  az: number;
  kind: "target" | "clutter" | null;
}

export interface Adsb {
  icao: string;
  x: number;
  y: number;
  vx: number;
  vy: number;
}

export interface Track {
  id: number;
  status: TrackStatus;
  klass: TrackClass;
  icao: string | null;
  x: number;
  y: number;
  vx: number;
  vy: number;
  speed: number;
  heading: number;
  turn_rate_dps: number;
  pos_cov: [[number, number], [number, number]];
  mode_probs: { cv: number; ct: number; mnv: number };
  age: number;
  history: [number, number][];
  predicted: [number, number][];
  flags: { adsb_mismatch: boolean; restricted_zone: boolean };
  quality?: TrackQuality | null; // upgrade 3
  explain?: TrackExplain | null;
}

export interface TrackQuality {
  score: number;
  level: "GOOD" | "FAIR" | "POOR";
  hit_ratio: number;
  hits: number;
  window: number;
  nis_mean: number | null;
  nis_bounds: [number, number] | null;
  nis_score: number;
  sigma_m: number;
  sigma_score: number;
  age_s: number;
  age_score: number;
  weights: { hit: number; nis: number; sigma: number; age: number };
}

export interface TrackExplain {
  last_plot_id: number | null;
  d2: number | null;
  gate: number;
  gate_center: [number, number] | null;
  gate_cov: [[number, number], [number, number]] | null;
  candidates: { plot_id: number; d2: number; inside: boolean }[];
  adsb_sigma: number | null;
  adsb_near: string | null;
  reasons: string[];
}

export interface Truth {
  id: number;
  kind: TruthKind;
  x: number;
  y: number;
  vx: number;
  vy: number;
  cooperative: boolean;
}

export interface Alert {
  id: string;
  level: AlertLevel;
  kind: AlertKind;
  a: number | null;
  b: number | null;
  cpa_m: number | null;
  tcpa_s: number | null;
  prob: number | null;
  x: number;
  y: number;
  message: string;
  state?: "NEW" | "ACKNOWLEDGED" | "CLEARED" | null; // upgrade 4
  explain?: { reason: string; cpa_m?: number; tcpa_s?: number; prob?: number; separation_m?: number; samples?: number; rule?: { tcpa_below_s: number; prob_above: number } } | null;
}

export interface Zone {
  id: string;
  type: string;
  polygon: [number, number][];
}

export interface MetricValues {
  rmse_raw_m: number | null;
  rmse_track_m: number | null;
  improvement_pct: number | null;
  detection_rate: number | null;
  false_tracks: number;
  id_swaps: number;
  track_losses: number;
  dark_detected: number;
  dark_total: number;
  dark_delay_s: number | null;
  dark_rmse_m?: number | null;
  mota?: number | null;
  idf1?: number | null;
  tracker_ms: number;
  confirmed_tracks: number;
  scans: number;
}

export interface Metrics extends MetricValues {
  window: MetricValues;
}

export interface Params {
  range_sigma: number;
  az_sigma_deg: number;
  pd: number;
  clutter_rate: number;
  adsb_enabled: boolean;
  adsb_spoof: boolean;
  adsb_dropout: number;
  scan_period: number;
  max_range: number;
  range_bias?: number; // upgrade 2: injected (simulated) bias = ground truth
  az_bias_deg?: number;
}

export interface CalibrationState {
  enabled: boolean;
  applied: boolean;
  pairs: number;
  min_pairs: number;
  range_bias_m: number;
  az_bias_deg: number;
  range_stderr_m: number | null;
  az_stderr_deg: number | null;
  converged: boolean;
  converged_at_s: number | null;
  rejected: number;
  quarantined: string[];
  injected: { range_bias_m: number; az_bias_deg: number } | null;
}

export interface ReplayInfo {
  name: string;
  index: number;
  total: number;
  playing: boolean;
  speed: number;
}

export interface Frame {
  t: number;
  scan: number;
  scenario: string;
  seed: number;
  running: boolean;
  speed: number;
  mode?: "live" | "replay"; // upgrade 1
  replay?: ReplayInfo | null;
  calibration?: CalibrationState | null; // upgrade 2
  data_source?: "simulated" | "imported"; // upgrade 5
  consistency?: { mean_nis: number | null; nis_expected: number; confirmed_tracks: number; mean_track_lifetime_s: number | null; fragmented_tracks: number } | null;
  params: Params;
  plots: Plot[];
  adsb: Adsb[];
  tracks: Track[];
  truth: Truth[];
  alerts: Alert[];
  zones: Zone[];
  metrics: Metrics;
}

export interface ScenarioInfo {
  name: string;
  title: string;
  description: string;
}

export type ParamsUpdate = Partial<
  Pick<Params, "range_sigma" | "az_sigma_deg" | "pd" | "clutter_rate" | "adsb_enabled" | "adsb_spoof" | "adsb_dropout" | "range_bias" | "az_bias_deg">
>;
