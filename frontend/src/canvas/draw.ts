// Pure drawing helpers for the radar scope (Canvas 2D).
import type { Alert, Plot, Track, Truth, Zone } from "../types";
import { CLASS_LABEL } from "../format";
import { covEllipse, niceRings, toScreen, type View } from "./transform";

export const C = {
  bg: "#040a14",
  ring: "rgba(61,245,143,0.16)",
  ringLabel: "rgba(61,245,143,0.55)",
  tick: "rgba(61,245,143,0.30)",
  sweep: "61,245,143",
  plot: "176,190,210",
  coop: "#2fd4ff",
  dark: "#ff4fd8",
  clutter: "#7c8aa3",
  unknown: "#c4cfe0",
  warning: "#ff3b5c",
  caution: "#ffb020",
  advisory: "#7aa7ff",
  zone: "255,59,92",
  truth: "rgba(255,255,255,0.85)",
  adsb: "#2fd4ff",
};

export function classColor(t: Track): string {
  if (t.klass === "cooperative") return C.coop;
  if (t.klass === "dark") return C.dark;
  if (t.klass === "clutter_suspect") return C.clutter;
  return C.unknown;
}

export function levelColor(level: Alert["level"]): string {
  return level === "warning" ? C.warning : level === "caution" ? C.caution : C.advisory;
}

export function drawBackground(ctx: CanvasRenderingContext2D, v: View, w: number, h: number, rangeM: number) {
  ctx.fillStyle = C.bg;
  ctx.fillRect(0, 0, w, h);
  const [ox, oy] = toScreen(v, 0, 0);
  const rMax = rangeM * v.scale;
  const glow = ctx.createRadialGradient(ox, oy, 0, ox, oy, rMax);
  glow.addColorStop(0, "rgba(16,60,40,0.30)");
  glow.addColorStop(1, "rgba(4,10,20,0)");
  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(ox, oy, rMax, 0, Math.PI * 2);
  ctx.fill();

  ctx.lineWidth = 1;
  ctx.font = "10px 'JetBrains Mono', monospace";
  ctx.textAlign = "left";
  ctx.textBaseline = "bottom";
  for (const r of niceRings(rangeM)) {
    ctx.strokeStyle = r === rangeM ? "rgba(61,245,143,0.35)" : C.ring;
    ctx.beginPath();
    ctx.arc(ox, oy, r * v.scale, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = C.ringLabel;
    ctx.fillText(`${(r / 1000).toFixed(r % 1000 ? 1 : 0)} km`, ox + 4, oy - r * v.scale - 2);
  }
  // Bearing spokes and labels every 30 degrees, small ticks every 10.
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (let deg = 0; deg < 360; deg += 10) {
    const a = (deg * Math.PI) / 180;
    const sx = Math.sin(a);
    const sy = -Math.cos(a);
    const major = deg % 30 === 0;
    ctx.strokeStyle = major ? C.tick : "rgba(61,245,143,0.18)";
    ctx.beginPath();
    ctx.moveTo(ox + sx * (rMax - (major ? 10 : 5)), oy + sy * (rMax - (major ? 10 : 5)));
    ctx.lineTo(ox + sx * rMax, oy + sy * rMax);
    ctx.stroke();
    if (major) {
      ctx.strokeStyle = "rgba(61,245,143,0.06)";
      ctx.beginPath();
      ctx.moveTo(ox, oy);
      ctx.lineTo(ox + sx * rMax, oy + sy * rMax);
      ctx.stroke();
      ctx.fillStyle = C.ringLabel;
      ctx.fillText(String(deg).padStart(3, "0"), ox + sx * (rMax + 10), oy + sy * (rMax + 10));
    }
  }
  // Radar site marker.
  ctx.fillStyle = "rgba(61,245,143,0.9)";
  ctx.beginPath();
  ctx.arc(ox, oy, 2.5, 0, Math.PI * 2);
  ctx.fill();
}

export function drawZones(ctx: CanvasRenderingContext2D, v: View, zones: Zone[], hatch: CanvasPattern | null) {
  for (const z of zones) {
    if (z.type === "corridor") {
      drawCorridor(ctx, v, z);
      continue;
    }
    ctx.beginPath();
    z.polygon.forEach(([x, y], i) => {
      const [sx, sy] = toScreen(v, x, y);
      if (i === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    });
    ctx.closePath();
    ctx.fillStyle = hatch ?? `rgba(${C.zone},0.08)`;
    ctx.fill();
    ctx.strokeStyle = `rgba(${C.zone},0.55)`;
    ctx.setLineDash([6, 4]);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.setLineDash([]);
    const [lx, ly] = toScreen(v, z.polygon[0][0], z.polygon[0][1]);
    ctx.font = "9px 'JetBrains Mono', monospace";
    ctx.fillStyle = `rgba(${C.zone},0.8)`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(`${z.id} RESTRICTED`, lx + 3, ly + 3);
  }
}

/** Upgrade 4: approach corridors and circuit area (cyan, dashed, no hatch). */
function drawCorridor(ctx: CanvasRenderingContext2D, v: View, z: Zone) {
  ctx.save();
  ctx.beginPath();
  z.polygon.forEach(([x, y], i) => {
    const [sx, sy] = toScreen(v, x, y);
    if (i === 0) ctx.moveTo(sx, sy);
    else ctx.lineTo(sx, sy);
  });
  ctx.closePath();
  const circuit = z.id === "CIRCUIT";
  ctx.fillStyle = circuit ? "rgba(47,212,255,0.025)" : "rgba(47,212,255,0.07)";
  ctx.fill();
  ctx.strokeStyle = circuit ? "rgba(47,212,255,0.25)" : "rgba(47,212,255,0.55)";
  ctx.setLineDash(circuit ? [2, 6] : [8, 4]);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.setLineDash([]);
  const xs = z.polygon.map((p) => p[0]);
  const ys = z.polygon.map((p) => p[1]);
  const [lx, ly] = toScreen(v, xs.reduce((a, b) => a + b) / xs.length, ys.reduce((a, b) => a + b) / ys.length);
  ctx.font = "9px 'JetBrains Mono', monospace";
  ctx.fillStyle = "rgba(47,212,255,0.75)";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  if (!circuit) ctx.fillText(z.id, lx, ly);
  ctx.restore();
}

/** Upgrade 4: what-if closest-approach geometry between two chosen tracks. */
export function drawWhatIf(ctx: CanvasRenderingContext2D, v: View, a: Track, b: Track, r: { tcpa: number; cpa: number; pa: [number, number]; pb: [number, number] }) {
  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.3;
  ctx.setLineDash([4, 4]);
  for (const [t, p] of [[a, r.pa], [b, r.pb]] as const) {
    const [x0, y0] = toScreen(v, t.x, t.y);
    const [x1, y1] = toScreen(v, p[0], p[1]);
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
  }
  ctx.setLineDash([]);
  const [ax, ay] = toScreen(v, r.pa[0], r.pa[1]);
  const [bx, by] = toScreen(v, r.pb[0], r.pb[1]);
  ctx.strokeStyle = "#ffb020";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx, by);
  ctx.stroke();
  const text = `WHAT-IF T${a.id}/T${b.id}: ${Math.round(r.cpa)} m in ${Math.round(r.tcpa)} s`;
  ctx.font = "700 11px 'JetBrains Mono', monospace";
  const w = ctx.measureText(text).width + 10;
  ctx.fillStyle = "rgba(4,10,20,0.85)";
  ctx.fillRect((ax + bx) / 2 + 8, (ay + by) / 2 - 9, w, 18);
  ctx.fillStyle = "#ffb020";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(text, (ax + bx) / 2 + 13, (ay + by) / 2);
  ctx.restore();
}

/** Upgrade 4: ruler between two world points. */
export function drawRuler(ctx: CanvasRenderingContext2D, v: View, pts: [number, number][], label: string | null) {
  if (!pts.length) return;
  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.fillStyle = "#ffffff";
  ctx.lineWidth = 1.5;
  const s = pts.map((p) => toScreen(v, p[0], p[1]));
  for (const [x, y] of s) {
    ctx.beginPath();
    ctx.arc(x, y, 3, 0, Math.PI * 2);
    ctx.fill();
  }
  if (s.length === 2 && label) {
    ctx.beginPath();
    ctx.moveTo(s[0][0], s[0][1]);
    ctx.lineTo(s[1][0], s[1][1]);
    ctx.stroke();
    ctx.font = "700 11px 'JetBrains Mono', monospace";
    const w = ctx.measureText(label).width + 10;
    const mx = (s[0][0] + s[1][0]) / 2;
    const my = (s[0][1] + s[1][1]) / 2;
    ctx.fillStyle = "rgba(4,10,20,0.85)";
    ctx.fillRect(mx + 6, my - 9, w, 18);
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(label, mx + 11, my);
  }
  ctx.restore();
}

export function makeHatch(ctx: CanvasRenderingContext2D, dpr: number): CanvasPattern | null {
  const s = Math.round(8 * dpr);
  const c = document.createElement("canvas");
  c.width = c.height = s;
  const g = c.getContext("2d");
  if (!g) return null;
  g.strokeStyle = `rgba(${C.zone},0.22)`;
  g.lineWidth = 1 * dpr;
  g.beginPath();
  g.moveTo(0, s);
  g.lineTo(s, 0);
  g.stroke();
  const p = ctx.createPattern(c, "repeat");
  p?.setTransform(new DOMMatrix().scale(1 / dpr));
  return p;
}

export function drawSweep(ctx: CanvasRenderingContext2D, v: View, rangeM: number, angleDeg: number) {
  const [ox, oy] = toScreen(v, 0, 0);
  const r = rangeM * v.scale;
  const toCanvas = (deg: number) => ((deg - 90) * Math.PI) / 180; // 0 deg = north, clockwise
  const slices = 24;
  const span = 42;
  for (let i = 0; i < slices; i++) {
    const a0 = angleDeg - span + (span * i) / slices;
    const a1 = a0 + span / slices + 0.3;
    ctx.fillStyle = `rgba(${C.sweep},${(0.16 * (i + 1)) / slices})`;
    ctx.beginPath();
    ctx.moveTo(ox, oy);
    ctx.arc(ox, oy, r, toCanvas(a0), toCanvas(a1));
    ctx.closePath();
    ctx.fill();
  }
  ctx.strokeStyle = `rgba(${C.sweep},0.85)`;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(ox, oy);
  const a = toCanvas(angleDeg);
  ctx.lineTo(ox + Math.cos(a) * r, oy + Math.sin(a) * r);
  ctx.stroke();
}

export function drawPlots(ctx: CanvasRenderingContext2D, v: View, plots: Plot[], alpha: number, debugClutter: boolean) {
  for (const p of plots) {
    const [sx, sy] = toScreen(v, p.x, p.y);
    const isClutter = debugClutter && p.kind === "clutter";
    ctx.fillStyle = isClutter ? `rgba(255,176,32,${alpha * 0.7})` : `rgba(${C.plot},${alpha})`;
    ctx.beginPath();
    ctx.arc(sx, sy, 1.9, 0, Math.PI * 2);
    ctx.fill();
  }
}

export function drawAdsb(ctx: CanvasRenderingContext2D, v: View, reports: { icao: string; x: number; y: number }[]) {
  ctx.strokeStyle = "rgba(47,212,255,0.75)";
  ctx.lineWidth = 1;
  ctx.font = "9px 'JetBrains Mono', monospace";
  ctx.fillStyle = "rgba(47,212,255,0.7)";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  for (const r of reports) {
    const [sx, sy] = toScreen(v, r.x, r.y);
    ctx.strokeRect(sx - 3.5, sy - 3.5, 7, 7);
    ctx.fillText(r.icao, sx + 6, sy - 7);
  }
}

export function drawTruth(ctx: CanvasRenderingContext2D, v: View, truth: Truth[]) {
  ctx.strokeStyle = C.truth;
  ctx.lineWidth = 1;
  for (const t of truth) {
    const [sx, sy] = toScreen(v, t.x, t.y);
    ctx.beginPath();
    ctx.moveTo(sx - 5, sy);
    ctx.lineTo(sx + 5, sy);
    ctx.moveTo(sx, sy - 5);
    ctx.lineTo(sx, sy + 5);
    ctx.stroke();
  }
}

function symbolPath(ctx: CanvasRenderingContext2D, t: Track, sx: number, sy: number, s: number) {
  ctx.beginPath();
  if (t.klass === "cooperative") {
    ctx.arc(sx, sy, s, 0, Math.PI * 2);
  } else if (t.klass === "dark") {
    ctx.moveTo(sx, sy - s * 1.25);
    ctx.lineTo(sx + s * 1.25, sy);
    ctx.lineTo(sx, sy + s * 1.25);
    ctx.lineTo(sx - s * 1.25, sy);
    ctx.closePath();
  } else if (t.klass === "clutter_suspect") {
    ctx.moveTo(sx, sy - s * 1.2);
    ctx.lineTo(sx + s * 1.1, sy + s * 0.8);
    ctx.lineTo(sx - s * 1.1, sy + s * 0.8);
    ctx.closePath();
  } else {
    ctx.rect(sx - s * 0.9, sy - s * 0.9, s * 1.8, s * 1.8);
  }
}

export interface Hit {
  id: number;
  sx: number;
  sy: number;
}

export function drawTracks(
  ctx: CanvasRenderingContext2D,
  v: View,
  tracks: Track[],
  opts: { trails: boolean; predicted: boolean; ellipses: boolean; selectedId: number | null; highlight: Set<number> },
): Hit[] {
  const hits: Hit[] = [];
  // Tentative tracks first (underneath), then confirmed.
  const ordered = [...tracks].sort((a, b) => Number(a.status !== "tentative") - Number(b.status !== "tentative"));
  for (const t of ordered) {
    const [sx, sy] = toScreen(v, t.x, t.y);
    const col = classColor(t);
    const tentative = t.status === "tentative";
    const deemph = t.klass === "clutter_suspect";
    const baseAlpha = tentative ? 0.35 : deemph ? 0.5 : 1;
    ctx.globalAlpha = baseAlpha;

    if (!tentative && opts.trails && t.history.length > 1) {
      for (let i = 1; i < t.history.length; i++) {
        const [x0, y0] = toScreen(v, t.history[i - 1][0], t.history[i - 1][1]);
        const [x1, y1] = toScreen(v, t.history[i][0], t.history[i][1]);
        ctx.strokeStyle = col;
        ctx.globalAlpha = baseAlpha * (0.08 + (0.5 * i) / t.history.length);
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
      ctx.globalAlpha = baseAlpha;
    }

    if (!tentative && opts.predicted && t.predicted.length) {
      ctx.strokeStyle = col;
      ctx.globalAlpha = baseAlpha * 0.55;
      ctx.setLineDash([3, 5]);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      for (const [px, py] of t.predicted) {
        const [qx, qy] = toScreen(v, px, py);
        ctx.lineTo(qx, qy);
      }
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = baseAlpha;
    }

    if (opts.ellipses && !tentative) {
      const e = covEllipse(t.pos_cov, 2);
      ctx.strokeStyle = col;
      ctx.globalAlpha = baseAlpha * 0.45;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.ellipse(sx, sy, Math.max(e.a * v.scale, 1), Math.max(e.b * v.scale, 1), -e.angle, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = baseAlpha;
    }

    // Velocity leader: where the target will be in 30 s.
    if (!tentative) {
      const [vx, vy] = toScreen(v, t.x + t.vx * 30, t.y + t.vy * 30);
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(vx, vy);
      ctx.stroke();
    }

    const size = tentative ? 3 : 5;
    symbolPath(ctx, t, sx, sy, size);
    if (tentative || t.status === "coasting") {
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.3;
      if (t.status === "coasting") ctx.setLineDash([2, 2]);
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.fillStyle = col;
      ctx.fill();
      ctx.strokeStyle = "rgba(4,10,20,0.9)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    // Upgrade 3: thin quality ring (arc length = score, colour = level).
    if (!tentative && t.quality) {
      const q = t.quality;
      ctx.globalAlpha = baseAlpha * 0.9;
      ctx.strokeStyle = q.level === "GOOD" ? "#3df58f" : q.level === "FAIR" ? "#ffb020" : "#ff3b5c";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(sx, sy, 8, -Math.PI / 2, -Math.PI / 2 + (2 * Math.PI * q.score) / 100);
      ctx.stroke();
      ctx.globalAlpha = baseAlpha;
    }

    const selected = opts.selectedId === t.id || opts.highlight.has(t.id);
    if (selected) {
      ctx.globalAlpha = 1;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(sx, sy, 11, 0, Math.PI * 2);
      ctx.stroke();
    }

    if (!tentative) {
      ctx.globalAlpha = deemph ? 0.55 : 1;
      ctx.font = "600 10.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const name = t.icao ?? CLASS_LABEL[t.klass];
      const label = `T${t.id} ${name}`;
      const sub = `${Math.round(t.speed)} m/s ${String(Math.round(t.heading)).padStart(3, "0")}°`;
      const lx = sx + 10;
      const ly = sy - 12;
      ctx.fillStyle = "rgba(4,10,20,0.72)";
      const wLabel = Math.max(ctx.measureText(label).width, ctx.measureText(sub).width) + 8;
      ctx.fillRect(lx - 3, ly - 8, wLabel, 25);
      ctx.fillStyle = col;
      ctx.fillText(label, lx + 1, ly - 1);
      ctx.font = "9.5px 'JetBrains Mono', monospace";
      ctx.fillStyle = "rgba(220,230,245,0.8)";
      ctx.fillText(sub, lx + 1, ly + 10);
      if (t.flags.adsb_mismatch || t.flags.restricted_zone) {
        const tag = t.flags.adsb_mismatch ? "ADS-B?" : "ZONE";
        ctx.font = "700 9px 'JetBrains Mono', monospace";
        const tw = ctx.measureText(tag).width + 6;
        ctx.fillStyle = t.flags.adsb_mismatch ? C.caution : C.warning;
        ctx.fillRect(lx - 3, ly + 18, tw, 12);
        ctx.fillStyle = "#040a14";
        ctx.fillText(tag, lx, ly + 24.5);
      }
    }
    ctx.globalAlpha = 1;
    if (!tentative) hits.push({ id: t.id, sx, sy });
  }
  return hits;
}

/** Upgrade 3: the 99% gate ellipse of a track and its candidate plots (green inside, red outside). */
export function drawGate(ctx: CanvasRenderingContext2D, v: View, t: Track, plots: Plot[]): boolean {
  const ex = t.explain;
  if (!ex || !ex.gate_center || !ex.gate_cov) return false;
  const [cx, cy] = toScreen(v, ex.gate_center[0], ex.gate_center[1]);
  const e = covEllipse(ex.gate_cov, Math.sqrt(ex.gate));
  ctx.save();
  ctx.strokeStyle = "rgba(122,167,255,0.95)";
  ctx.fillStyle = "rgba(122,167,255,0.08)";
  ctx.setLineDash([5, 3]);
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.ellipse(cx, cy, Math.max(e.a * v.scale, 2), Math.max(e.b * v.scale, 2), -e.angle, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.setLineDash([]);
  // Mahalanobis test of each plot against the same gate covariance.
  const [[a, b], [, d]] = ex.gate_cov;
  const det = a * d - b * b;
  const reach = 3 * Math.max(e.a, 50);
  for (const p of plots) {
    const dx = p.x - ex.gate_center[0];
    const dy = p.y - ex.gate_center[1];
    if (Math.hypot(dx, dy) > reach || det <= 0) continue;
    const d2 = (d * dx * dx - 2 * b * dx * dy + a * dy * dy) / det;
    const [sx, sy] = toScreen(v, p.x, p.y);
    ctx.fillStyle = d2 <= ex.gate ? "#3df58f" : "#ff3b5c";
    ctx.beginPath();
    ctx.arc(sx, sy, 3.2, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.font = "600 10px 'JetBrains Mono', monospace";
  ctx.fillStyle = "rgba(122,167,255,0.95)";
  ctx.textAlign = "left";
  ctx.fillText(`99% gate · d² ≤ ${ex.gate}`, cx + e.a * v.scale + 4, cy - 4);
  ctx.restore();
  return true;
}

export function drawAlerts(ctx: CanvasRenderingContext2D, v: View, alerts: Alert[], tracks: Map<number, Track>, now: number) {
  const pulse = 0.55 + 0.45 * Math.sin(now / 160);
  for (const al of alerts) {
    if (al.kind !== "conflict" || al.a === null || al.b === null) continue;
    const ta = tracks.get(al.a);
    const tb = tracks.get(al.b);
    if (!ta || !tb) continue;
    const col = levelColor(al.level);
    const [ax, ay] = toScreen(v, ta.x, ta.y);
    const [bx, by] = toScreen(v, tb.x, tb.y);
    const [cx, cy] = toScreen(v, al.x, al.y);
    ctx.globalAlpha = al.level === "warning" ? pulse : 0.85;
    ctx.strokeStyle = col;
    ctx.lineWidth = al.level === "warning" ? 2 : 1.3;
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(cx, cy);
    ctx.lineTo(bx, by);
    ctx.stroke();
    // Closest-approach marker.
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(cx - 6, cy - 6);
    ctx.lineTo(cx + 6, cy + 6);
    ctx.moveTo(cx + 6, cy - 6);
    ctx.lineTo(cx - 6, cy + 6);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(cx, cy, 10, 0, Math.PI * 2);
    ctx.stroke();
    ctx.globalAlpha = 1;
    const text = `${Math.round(al.cpa_m ?? 0)} m · ${Math.round(al.tcpa_s ?? 0)} s`;
    ctx.font = "700 10.5px 'JetBrains Mono', monospace";
    const tw = ctx.measureText(text).width + 8;
    ctx.fillStyle = col;
    ctx.fillRect(cx + 12, cy + 6, tw, 15);
    ctx.fillStyle = "#040a14";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(text, cx + 16, cy + 13.5);
  }
  ctx.globalAlpha = 1;
}
