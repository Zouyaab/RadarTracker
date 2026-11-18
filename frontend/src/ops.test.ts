import { describe, expect, it } from "vitest";
import { AlertSound, PATTERNS } from "./audio";
import { closestApproach, rangeBearing } from "./ops";

describe("closest approach (matches backend analytic cases)", () => {
  it("head-on with offset", () => {
    const r = closestApproach({ x: 0, y: 0, vx: 100, vy: 0 }, { x: 10000, y: 300, vx: -100, vy: 0 });
    expect(r.tcpa).toBeCloseTo(50, 9);
    expect(r.cpa).toBeCloseTo(300, 9);
  });
  it("diverging clips to now, parallel keeps distance", () => {
    expect(closestApproach({ x: 0, y: 0, vx: 0, vy: 0 }, { x: 1000, y: 0, vx: 50, vy: 0 }).tcpa).toBe(0);
    expect(closestApproach({ x: 0, y: 0, vx: 30, vy: 0 }, { x: 0, y: 800, vx: 30, vy: 0 }).cpa).toBeCloseTo(800, 9);
  });
  it("right-angle crossing meets", () => {
    const r = closestApproach({ x: 0, y: 0, vx: 50, vy: 0 }, { x: 1000, y: -1000, vx: 0, vy: 50 });
    expect(r.tcpa).toBeCloseTo(20, 9);
    expect(r.cpa).toBeCloseTo(0, 6);
  });
});

it("range and bearing", () => {
  const r = rangeBearing([0, 0], [1000, 1000]);
  expect(r.range).toBeCloseTo(1414.21, 1);
  expect(r.bearing).toBeCloseTo(45, 9);
  expect(rangeBearing([0, 0], [-10, 0]).bearing).toBeCloseTo(270, 9);
});

describe("alert sound with a mocked AudioContext", () => {
  function mockCtx() {
    const started: number[] = [];
    const freqs: number[] = [];
    const param = () => ({ setValueAtTime: (v: number) => freqs.push(v), exponentialRampToValueAtTime: () => undefined });
    const ctx = {
      currentTime: 10,
      state: "suspended" as AudioContextState,
      destination: {} as AudioDestinationNode,
      resumed: 0,
      resume() {
        this.resumed += 1;
        return Promise.resolve();
      },
      createOscillator: () => ({ type: "", frequency: param(), connect: () => undefined, start: (t: number) => started.push(t), stop: () => undefined }),
      createGain: () => ({ gain: { setValueAtTime: () => undefined, exponentialRampToValueAtTime: () => undefined }, connect: () => undefined }),
    };
    return { ctx, started, freqs };
  }

  it("is silent until enabled, then plays different patterns", () => {
    const m = mockCtx();
    const s = new AlertSound(() => m.ctx as unknown as AudioContext);
    expect(s.play("warning")).toBe(0);
    s.enable();
    expect(m.ctx.resumed).toBe(1);
    expect(s.play("caution")).toBe(PATTERNS.caution.length);
    expect(s.play("warning")).toBe(PATTERNS.warning.length);
    expect(m.started.length).toBe(PATTERNS.caution.length + PATTERNS.warning.length);
    expect(PATTERNS.warning.map((p) => p[0])).not.toEqual(PATTERNS.caution.map((p) => p[0]));
    // Tones are scheduled in increasing time order.
    expect([...m.started].sort((a, b) => a - b)).toEqual(m.started.slice(0, PATTERNS.caution.length).concat(m.started.slice(PATTERNS.caution.length)).sort((a, b) => a - b));
  });

  it("mute stops new beeps", () => {
    const m = mockCtx();
    const s = new AlertSound(() => m.ctx as unknown as AudioContext);
    s.enable();
    s.setMuted(true);
    expect(s.play("warning")).toBe(0);
    expect(m.started.length).toBe(0);
  });
});
