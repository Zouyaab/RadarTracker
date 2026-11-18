import { describe, expect, it } from "vitest";
import { azimuthDeg, covEllipse, makeView, niceRings, toScreen, toWorld, zoomAbout } from "./transform";

describe("world <-> screen", () => {
  const v = makeView(800, 600, 15000);

  it("puts the radar at the centre and north up", () => {
    expect(toScreen(v, 0, 0)).toEqual([400, 300]);
    const [, yNorth] = toScreen(v, 0, 10000);
    expect(yNorth).toBeLessThan(300);
    const [xEast] = toScreen(v, 10000, 0);
    expect(xEast).toBeGreaterThan(400);
  });

  it("max range fits inside the smaller side", () => {
    const [, y] = toScreen(v, 0, 15000);
    expect(y).toBeGreaterThanOrEqual(0);
    expect(y).toBeCloseTo(18, 5);
  });

  it("round-trips", () => {
    const p = toScreen(v, 1234.5, -6789.25);
    const [x, y] = toWorld(v, p[0], p[1]);
    expect(x).toBeCloseTo(1234.5, 6);
    expect(y).toBeCloseTo(-6789.25, 6);
  });

  it("zoom about the cursor keeps that world point fixed", () => {
    const before = toWorld(v, 600, 150);
    const z = zoomAbout(v, 600, 150, 2, v.scale);
    const v2 = makeView(800, 600, 15000, z.zoom, z.panX, z.panY);
    const after = toWorld(v2, 600, 150);
    expect(after[0]).toBeCloseTo(before[0], 6);
    expect(after[1]).toBeCloseTo(before[1], 6);
    expect(z.zoom).toBeCloseTo(2, 6);
  });
});

describe("azimuth", () => {
  it("is clockwise from north", () => {
    expect(azimuthDeg(0, 1)).toBeCloseTo(0);
    expect(azimuthDeg(1, 0)).toBeCloseTo(90);
    expect(azimuthDeg(0, -1)).toBeCloseTo(180);
    expect(azimuthDeg(-1, 0)).toBeCloseTo(270);
  });
});

describe("covariance ellipse", () => {
  it("axis-aligned", () => {
    const e = covEllipse([[400, 0], [0, 100]], 2);
    expect(e.a).toBeCloseTo(40);
    expect(e.b).toBeCloseTo(20);
    expect(e.angle).toBeCloseTo(0);
  });
  it("rotated 45 degrees", () => {
    const e = covEllipse([[250, 150], [150, 250]], 1);
    expect(e.a).toBeCloseTo(20);
    expect(e.b).toBeCloseTo(10);
    expect(e.angle).toBeCloseTo(Math.PI / 4);
  });
});

it("range rings", () => {
  expect(niceRings(15000)).toEqual([2500, 5000, 7500, 10000, 12500, 15000]);
  expect(niceRings(5000)).toEqual([1000, 2000, 3000, 4000, 5000]);
});
