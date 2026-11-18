// Upgrade 4: operator tools. Same closest-approach formula as the backend (backend/orbitron/conflict/cpa.py).
import type { Track } from "./types";

export interface Cpa {
  tcpa: number; // s, clipped to [0, horizon]
  cpa: number; // m
  pa: [number, number]; // position of A at tcpa
  pb: [number, number];
}

/** tcpa = -(dr . dv) / |dv|^2 clipped to [0, horizon]; cpa = |dr + dv tcpa|. */
export function closestApproach(a: Pick<Track, "x" | "y" | "vx" | "vy">, b: Pick<Track, "x" | "y" | "vx" | "vy">, horizon = 120): Cpa {
  const drx = b.x - a.x;
  const dry = b.y - a.y;
  const dvx = b.vx - a.vx;
  const dvy = b.vy - a.vy;
  const vv = dvx * dvx + dvy * dvy;
  let t = vv > 1e-12 ? -(drx * dvx + dry * dvy) / vv : 0;
  t = Math.min(Math.max(t, 0), horizon);
  const cpa = Math.hypot(drx + dvx * t, dry + dvy * t);
  return { tcpa: t, cpa, pa: [a.x + a.vx * t, a.y + a.vy * t], pb: [b.x + b.vx * t, b.y + b.vy * t] };
}

/** Range (m) and bearing (degrees clockwise from north) from p to q. */
export function rangeBearing(p: [number, number], q: [number, number]): { range: number; bearing: number } {
  const dx = q[0] - p[0];
  const dy = q[1] - p[1];
  return { range: Math.hypot(dx, dy), bearing: ((Math.atan2(dx, dy) * 180) / Math.PI + 360) % 360 };
}
