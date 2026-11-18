// Offline mock of the backend stream (VITE_MOCK=1). It is NOT the tracker: tracks are truth plus
// small noise, only so the UI can be developed and tested without Python. Numbers it shows are
// labelled by the SIMULATED badge and scenario name "mock".
import type { Frame, Plot, Track, Truth } from "../types";

function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function gauss(r: () => number) {
  const u = Math.max(r(), 1e-9);
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r());
}

interface MockTarget extends Truth {
  turn: number;
}

export class MockStream {
  private timer: number | undefined;
  private t = 0;
  private scan = 0;
  private running = true;
  private speed = 1;
  private r = rng(7);
  private targets: MockTarget[] = [];
  private hist = new Map<number, [number, number][]>();
  private params = {
    range_sigma: 30, az_sigma_deg: 0.5, pd: 0.9, clutter_rate: 6, adsb_enabled: true, adsb_spoof: false,
    adsb_dropout: 0, scan_period: 2, max_range: 15000,
  };
  private sqRaw = 0;
  private nRaw = 0;
  private sqTrk = 0;
  private nTrk = 0;

  constructor(private emit: (f: Frame) => void) {
    this.reset();
  }

  private reset() {
    this.t = 0;
    this.scan = 0;
    this.r = rng(7);
    this.hist.clear();
    this.sqRaw = this.nRaw = this.sqTrk = this.nTrk = 0;
    this.targets = [
      { id: 1, kind: "glider", x: -5200, y: 6200, vx: 25, vy: 0, cooperative: false, turn: 0.096 },
      { id: 2, kind: "light", x: -3800, y: -2600, vx: 0, vy: 55, cooperative: true, turn: 0.02 },
      { id: 3, kind: "drone", x: 6200, y: -5200, vx: -6, vy: -10, cooperative: false, turn: -0.05 },
      { id: 4, kind: "light", x: -9000, y: -6000, vx: 60, vy: 35, cooperative: true, turn: 0 },
    ];
  }

  start() {
    const tick = () => {
      if (this.running) this.step();
      this.timer = window.setTimeout(tick, (this.params.scan_period * 1000) / this.speed);
    };
    this.step();
    this.timer = window.setTimeout(tick, (this.params.scan_period * 1000) / this.speed);
  }

  stop() {
    window.clearTimeout(this.timer);
  }

  control(path: string, body: unknown): unknown {
    const b = (body ?? {}) as Record<string, unknown>;
    if (path === "/api/scenarios") return [{ name: "mock", title: "Mock stream", description: "Frontend-only mock data" }];
    if (path === "/api/control") {
      if (typeof b.speed === "number") this.speed = b.speed;
      if (b.action === "play") this.running = true;
      if (b.action === "pause") this.running = false;
      if (b.action === "reset") { this.reset(); this.step(); }
      if (b.action === "step") { this.running = false; this.step(); }
      return { running: this.running, speed: this.speed };
    }
    if (path === "/api/params" || path === "/api/scenario") {
      const p = (path === "/api/scenario" ? b.params : b) as Record<string, number | boolean> | undefined;
      if (p) Object.assign(this.params, Object.fromEntries(Object.entries(p).filter(([, v]) => v !== undefined && v !== null)));
      return this.params;
    }
    return null;
  }

  private step() {
    const dt = this.scan === 0 ? 0 : this.params.scan_period;
    this.t += dt;
    const r = this.r;
    for (const g of this.targets) {
      const h = Math.atan2(g.vx, g.vy) + g.turn * dt;
      const v = Math.hypot(g.vx, g.vy);
      g.vx = v * Math.sin(h);
      g.vy = v * Math.cos(h);
      g.x += g.vx * dt;
      g.y += g.vy * dt;
    }
    const plots: Plot[] = [];
    let pid = this.scan * 100;
    const sa = (this.params.az_sigma_deg * Math.PI) / 180;
    for (const g of this.targets) {
      if (r() > this.params.pd) continue;
      const rr = Math.hypot(g.x, g.y) + this.params.range_sigma * gauss(r);
      const az = Math.atan2(g.x, g.y) + sa * gauss(r);
      const p = { id: pid++, x: rr * Math.sin(az), y: rr * Math.cos(az), range: rr, az: ((az * 180) / Math.PI + 360) % 360, kind: "target" as const };
      this.sqRaw += (p.x - g.x) ** 2 + (p.y - g.y) ** 2;
      this.nRaw += 1;
      plots.push(p);
    }
    const nClutter = Math.round(this.params.clutter_rate * (0.5 + r()));
    for (let i = 0; i < nClutter; i++) {
      const rr = this.params.max_range * Math.sqrt(r());
      const az = r() * 2 * Math.PI;
      plots.push({ id: pid++, x: rr * Math.sin(az), y: rr * Math.cos(az), range: rr, az: (az * 180) / Math.PI, kind: "clutter" });
    }
    const tracks: Track[] = this.targets.map((g) => {
      const x = g.x + 12 * gauss(r);
      const y = g.y + 12 * gauss(r);
      this.sqTrk += (x - g.x) ** 2 + (y - g.y) ** 2;
      this.nTrk += 1;
      const h = this.hist.get(g.id) ?? [];
      h.push([x, y]);
      if (h.length > 30) h.shift();
      this.hist.set(g.id, h);
      const speed = Math.hypot(g.vx, g.vy);
      return {
        id: g.id, status: this.scan < 2 ? "tentative" : "confirmed",
        klass: g.cooperative ? "cooperative" : this.scan > 6 ? "dark" : "unknown",
        icao: g.cooperative ? `MK-${g.id}0${g.id}` : null, x, y, vx: g.vx, vy: g.vy, speed,
        heading: ((Math.atan2(g.vx, g.vy) * 180) / Math.PI + 360) % 360, turn_rate_dps: 0,
        pos_cov: [[400, 0], [0, 400]], mode_probs: { cv: 0.8, ct: 0.15, mnv: 0.05 }, age: this.t,
        history: [...h], predicted: Array.from({ length: 12 }, (_, k) => [x + g.vx * 5 * (k + 1), y + g.vy * 5 * (k + 1)] as [number, number]),
        flags: { adsb_mismatch: false, restricted_zone: false },
      };
    });
    const raw = this.nRaw ? Math.sqrt(this.sqRaw / this.nRaw) : null;
    const trk = this.nTrk ? Math.sqrt(this.sqTrk / this.nTrk) : null;
    const values = {
      rmse_raw_m: raw, rmse_track_m: trk, improvement_pct: raw && trk ? (1 - trk / raw) * 100 : null,
      detection_rate: this.params.pd, false_tracks: 0, id_swaps: 0, track_losses: 0, dark_detected: this.scan > 6 ? 2 : 0,
      dark_total: 2, dark_delay_s: null, tracker_ms: 1, confirmed_tracks: tracks.length, scans: this.scan + 1,
    };
    this.emit({
      t: this.t, scan: this.scan, scenario: "mock", seed: 7, running: this.running, speed: this.speed,
      params: { ...this.params }, plots, adsb: [], tracks,
      truth: this.targets.map(({ turn: _turn, ...rest }) => rest),
      alerts: [], zones: [{ id: "Z1", type: "restricted", polygon: [[-1600, -650], [1600, -650], [1600, 650], [-1600, 650]] }],
      metrics: { ...values, window: values },
    });
    this.scan += 1;
  }
}
