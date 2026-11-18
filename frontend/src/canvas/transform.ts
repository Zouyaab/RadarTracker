// World (metres, x east, y north) <-> screen (CSS pixels, y down) for the radar scope.

export interface View {
  cx: number; // screen centre x (px)
  cy: number; // screen centre y (px)
  scale: number; // px per metre
  panX: number; // world x at screen centre (m)
  panY: number; // world y at screen centre (m)
}

export function makeView(width: number, height: number, rangeM: number, zoom = 1, panX = 0, panY = 0): View {
  const radiusPx = Math.min(width, height) / 2 - 18;
  return { cx: width / 2, cy: height / 2, scale: (radiusPx / rangeM) * zoom, panX, panY };
}

export function toScreen(v: View, x: number, y: number): [number, number] {
  return [v.cx + (x - v.panX) * v.scale, v.cy - (y - v.panY) * v.scale];
}

export function toWorld(v: View, sx: number, sy: number): [number, number] {
  return [(sx - v.cx) / v.scale + v.panX, -(sy - v.cy) / v.scale + v.panY];
}

/** Azimuth in degrees clockwise from north of a world point as seen from the radar. */
export function azimuthDeg(x: number, y: number): number {
  const a = (Math.atan2(x, y) * 180) / Math.PI;
  return (a + 360) % 360;
}

/** Zoom about a screen point so the world point under the cursor stays put. */
export function zoomAbout(v: View, sx: number, sy: number, factor: number, baseScale: number): { zoom: number; panX: number; panY: number } {
  const [wx, wy] = toWorld(v, sx, sy);
  const newScale = Math.min(Math.max(v.scale * factor, baseScale * 0.6), baseScale * 40);
  const panX = wx - (sx - v.cx) / newScale;
  const panY = wy + (sy - v.cy) / newScale;
  return { zoom: newScale / baseScale, panX, panY };
}

/** Axes of the k-sigma ellipse for a 2x2 covariance (in world metres). */
export function covEllipse(cov: [[number, number], [number, number]], k = 2): { a: number; b: number; angle: number } {
  const [[sxx, sxy], [, syy]] = cov;
  const tr = sxx + syy;
  const det = sxx * syy - sxy * sxy;
  const disc = Math.sqrt(Math.max(tr * tr / 4 - det, 0));
  const l1 = tr / 2 + disc;
  const l2 = Math.max(tr / 2 - disc, 0);
  const angle = Math.abs(sxy) < 1e-12 ? (sxx >= syy ? 0 : Math.PI / 2) : Math.atan2(l1 - sxx, sxy);
  return { a: k * Math.sqrt(l1), b: k * Math.sqrt(l2), angle };
}

export function niceRings(rangeM: number): number[] {
  const step = rangeM <= 6000 ? 1000 : rangeM <= 16000 ? 2500 : 5000;
  const out: number[] = [];
  for (let r = step; r <= rangeM + 1; r += step) out.push(r);
  return out;
}
