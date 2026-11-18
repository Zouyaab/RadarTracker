import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import { computeTicks, jumpToAlert, parseRecording, type Tick } from "./recording";

const demo = (name: string) =>
  parseRecording(gunzipSync(readFileSync(new URL(`../../public/recordings/${name}.jsonl.gz`, import.meta.url))).toString("utf-8"));

describe("recording files", () => {
  it("parses a committed demo recording", () => {
    const { header, frames } = demo("demo_dark_glider_conflict");
    expect(header.scenario).toBe("dark_glider_conflict");
    expect(header.seed).toBe(7);
    expect(frames.length).toBe(header.n_frames);
    expect(frames.map((f) => f.scan)).toEqual(frames.map((_, i) => i));
  });

  it("ticks match the alerts inside the frames", () => {
    const { frames } = demo("demo_dark_glider_conflict");
    const ticks = computeTicks(frames);
    for (const t of ticks) {
      const levels = frames[t.index].alerts.map((a) => a.level);
      expect(levels).toContain(t.level);
      if (t.level === "caution") expect(levels).not.toContain("warning");
    }
    const withAlerts = frames.filter((f) => f.alerts.some((a) => a.level !== "advisory")).length;
    expect(ticks.length).toBe(withAlerts);
    expect(ticks.some((t) => t.level === "warning")).toBe(true);
  });

  it("rejects files without a header", () => {
    expect(() => parseRecording('{"t": 0}\n')).toThrow(/header/);
  });
});

describe("jump to alert", () => {
  const ticks: Tick[] = [5, 6, 7, 20, 21].map((index) => ({ index, scan: index, t: index * 2, level: "warning" }));
  it("jumps to the start of the next and previous alert run", () => {
    expect(jumpToAlert(ticks, 0, 1)).toBe(5);
    expect(jumpToAlert(ticks, 5, 1)).toBe(20);
    expect(jumpToAlert(ticks, 21, -1)).toBe(20);
    expect(jumpToAlert(ticks, 20, -1)).toBe(5);
    expect(jumpToAlert(ticks, 21, 1)).toBeNull();
  });
});
