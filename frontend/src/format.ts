import type { Track, TrackClass } from "./types";

export const CLASS_LABEL: Record<TrackClass, string> = {
  cooperative: "COOP",
  dark: "DARK",
  clutter_suspect: "CLUTTER?",
  unknown: "UNKNOWN",
};

export function fmt(v: number | null | undefined, digits = 0, unit = ""): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "--";
  return `${v.toFixed(digits)}${unit}`;
}

export function fmtTime(t: number): string {
  const m = Math.floor(t / 60);
  const s = Math.floor(t % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function trackLabel(t: Track): string {
  const name = t.icao ?? CLASS_LABEL[t.klass];
  return `T${t.id} ${name} ${Math.round(t.speed)} m/s`;
}

export function pct(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "--" : `${(v * 100).toFixed(digits)}%`;
}
