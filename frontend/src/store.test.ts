import { describe, expect, it } from "vitest";
import { HISTORY_LEN, appendHistory } from "./store";
import { chartRows, bestMethod, type BenchmarkResults } from "./benchmark";
import { fmt, fmtTime, pct } from "./format";
import type { Frame } from "./types";

function frame(scan: number, raw = 70, trk = 35): Frame {
  const mv = {
    rmse_raw_m: raw, rmse_track_m: trk, improvement_pct: 50, detection_rate: 0.9, false_tracks: 0, id_swaps: 0,
    track_losses: 0, dark_detected: 0, dark_total: 0, dark_delay_s: null, tracker_ms: 1, confirmed_tracks: 0, scans: scan + 1,
  };
  return {
    t: scan * 2, scan, scenario: "normal", seed: 7, running: true, speed: 1,
    params: { range_sigma: 30, az_sigma_deg: 0.5, pd: 0.9, clutter_rate: 6, adsb_enabled: true, adsb_spoof: false, adsb_dropout: 0, scan_period: 2, max_range: 15000 },
    plots: [], adsb: [], tracks: [], truth: [], alerts: [], zones: [], metrics: { ...mv, window: mv },
  };
}

describe("metric history", () => {
  it("appends one point per new scan", () => {
    let h = appendHistory([], frame(0));
    h = appendHistory(h, frame(1));
    h = appendHistory(h, frame(1)); // duplicate frame (status re-broadcast) is ignored
    expect(h.map((p) => p.scan)).toEqual([0, 1]);
  });

  it("caps at HISTORY_LEN", () => {
    let h = appendHistory([], frame(0));
    for (let i = 1; i < HISTORY_LEN + 25; i++) h = appendHistory(h, frame(i));
    expect(h.length).toBe(HISTORY_LEN);
    expect(h[h.length - 1].scan).toBe(HISTORY_LEN + 24);
  });

  it("restarts after a reset", () => {
    let h = appendHistory([], frame(10));
    h = appendHistory(h, frame(11));
    h = appendHistory(h, frame(0));
    expect(h.map((p) => p.scan)).toEqual([0]);
  });
});

describe("formatters", () => {
  it("handles missing values", () => {
    expect(fmt(null)).toBe("--");
    expect(fmt(12.345, 1, " m")).toBe("12.3 m");
    expect(pct(0.912)).toBe("91%");
    expect(fmtTime(125)).toBe("02:05");
  });
});

describe("benchmark helpers", () => {
  const res = {
    scenarios: ["crossing"],
    methods: [{ id: "nn_ab", label: "NN", description: "" }, { id: "ours_full", label: "Ours", description: "" }],
    results: { crossing: { nn_ab: { rmse_m: { mean: 50, ci: 2, n: 20 } }, ours_full: { rmse_m: { mean: 30, ci: 1, n: 20 } } } },
  } as unknown as BenchmarkResults;

  it("builds chart rows", () => {
    expect(chartRows(res, "rmse_m", ["nn_ab", "ours_full"])).toEqual([{ scenario: "crossing", key: "crossing", nn_ab: 50, ours_full: 30 }]);
  });

  it("picks the best method", () => {
    expect(bestMethod(res, "crossing", "rmse_m", "lower")).toBe("ours_full");
    expect(bestMethod(res, "crossing", "rmse_m", "higher")).toBe("nn_ab");
  });
});
