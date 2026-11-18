// Recording files: gzip-compressed JSON lines. Line 1 is a header, every other line is one Frame.
import type { Frame } from "../types";

export interface RecordingHeader {
  type: "header";
  name: string;
  scenario: string;
  seed: number;
  n_frames: number;
  t_start?: number;
  t_end?: number;
  params?: unknown;
}

export interface Tick {
  index: number;
  scan: number;
  t: number;
  level: "warning" | "caution";
}

export interface StaticRecording {
  name: string;
  scenario: string;
  seed: number;
  n_frames: number;
  t_end: number;
  size_kb: number;
  file: string;
}

export function parseRecording(text: string): { header: RecordingHeader; frames: Frame[] } {
  const lines = text.split("\n").filter((l) => l.trim().length > 0);
  if (lines.length === 0) throw new Error("empty recording");
  const header = JSON.parse(lines[0]) as RecordingHeader;
  if (header.type !== "header") throw new Error("not an Orbitron recording (missing header)");
  return { header, frames: lines.slice(1).map((l) => JSON.parse(l) as Frame) };
}

/** Highest alert level per frame (warning beats caution), for the timeline ticks. */
export function computeTicks(frames: Frame[]): Tick[] {
  const out: Tick[] = [];
  frames.forEach((f, index) => {
    const levels = new Set(f.alerts.map((a) => a.level));
    const level = levels.has("warning") ? "warning" : levels.has("caution") ? "caution" : null;
    if (level) out.push({ index, scan: f.scan, t: f.t, level });
  });
  return out;
}

/** Index of the next (dir = 1) or previous (dir = -1) frame that starts a new alert run. */
export function jumpToAlert(ticks: Tick[], index: number, dir: 1 | -1): number | null {
  const starts = ticks.filter((t, i) => i === 0 || ticks[i - 1].index !== t.index - 1 || ticks[i - 1].level !== t.level);
  if (dir > 0) return starts.find((t) => t.index > index)?.index ?? null;
  const prev = starts.filter((t) => t.index < index);
  return prev.length ? prev[prev.length - 1].index : null;
}

/** Decompress gzip bytes; if a server already decoded them (Content-Encoding: gzip), use them as-is. */
export async function gunzipText(buf: ArrayBuffer): Promise<string> {
  const head = new Uint8Array(buf, 0, Math.min(2, buf.byteLength));
  const isGzip = head.length === 2 && head[0] === 0x1f && head[1] === 0x8b;
  if (!isGzip) return new TextDecoder().decode(buf);
  const stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"));
  return await new Response(stream).text();
}

export async function fetchRecording(url: string): Promise<{ header: RecordingHeader; frames: Frame[] }> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`could not load ${url} (${res.status})`);
  return parseRecording(await gunzipText(await res.arrayBuffer()));
}

export async function fetchStaticIndex(): Promise<StaticRecording[]> {
  try {
    const res = await fetch("recordings/index.json", { cache: "no-store" });
    if (!res.ok) return [];
    return (await res.json()) as StaticRecording[];
  } catch {
    return [];
  }
}
