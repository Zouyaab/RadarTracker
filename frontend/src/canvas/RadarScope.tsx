import { useEffect, useRef } from "react";
import { useStore } from "../store";
import type { Plot, Track } from "../types";
import { closestApproach, rangeBearing } from "../ops";
import { drawAdsb, drawAlerts, drawBackground, drawGate, drawRuler, drawWhatIf, drawPlots, drawSweep, drawTracks, drawTruth, drawZones, makeHatch, type Hit } from "./draw";
import { azimuthDeg, makeView, toWorld, zoomAbout, type View } from "./transform";

const PLOT_SCANS = 3;
const reducedMotion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Radar PPI scope. Draws in its own requestAnimationFrame loop, reading the store directly. */
export function RadarScope() {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const readoutRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const wrap = wrapRef.current!;
    const ctx = canvas.getContext("2d")!;
    let w = 0;
    let h = 0;
    let dpr = 1;
    let hatch: CanvasPattern | null = null;
    let raf = 0;
    const nav = { zoom: 1, panX: 0, panY: 0 };
    let view: View = makeView(1, 1, 15000);
    let hits: Hit[] = [];
    const plotBuf: { scan: number; plots: Plot[] }[] = [];
    let lastKey = "";
    let drag: { x: number; y: number; panX: number; panY: number; moved: boolean } | null = null;
    let focusAnim: { fromX: number; fromY: number; toX: number; toY: number; start: number } | null = null;
    let lastFocusAt = 0;

    const resize = () => {
      const r = wrap.getBoundingClientRect();
      dpr = window.devicePixelRatio || 1;
      w = Math.max(r.width, 50);
      h = Math.max(r.height, 50);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      hatch = makeHatch(ctx, dpr);
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    resize();

    const frameLoop = (now: number) => {
      const s = useStore.getState();
      const f = s.frame;
      const rangeM = f?.params.max_range ?? 15000;

      if (s.focus && s.focus.at !== lastFocusAt) {
        lastFocusAt = s.focus.at;
        focusAnim = { fromX: nav.panX, fromY: nav.panY, toX: s.focus.x, toY: s.focus.y, start: now };
        nav.zoom = Math.max(nav.zoom, 3);
      }
      if (focusAnim) {
        const k = Math.min((now - focusAnim.start) / (reducedMotion ? 1 : 450), 1);
        const e = 1 - (1 - k) ** 3;
        nav.panX = focusAnim.fromX + (focusAnim.toX - focusAnim.fromX) * e;
        nav.panY = focusAnim.fromY + (focusAnim.toY - focusAnim.fromY) * e;
        if (k >= 1) focusAnim = null;
      }

      view = makeView(w, h, rangeM, nav.zoom, nav.panX, nav.panY);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      drawBackground(ctx, view, w, h, rangeM);

      if (f) {
        const key = `${f.scenario}:${f.seed}:${f.scan}`;
        if (key !== lastKey) {
          if (!lastKey.startsWith(`${f.scenario}:${f.seed}:`) || plotBuf.length && f.scan < plotBuf[plotBuf.length - 1].scan) {
            plotBuf.length = 0;
          }
          lastKey = key;
          plotBuf.push({ scan: f.scan, plots: f.plots });
          while (plotBuf.length > PLOT_SCANS) plotBuf.shift();
        }
        drawZones(ctx, view, f.zones, hatch);

        const periodMs = (f.params.scan_period * 1000) / Math.max(f.speed, 0.25);
        const progress = f.running ? Math.min((now - s.frameAt) / periodMs, 1) : 1;
        const sweepDeg = progress * 360;
        if (!reducedMotion) drawSweep(ctx, view, rangeM, f.running ? sweepDeg : 0);

        if (s.layers.raw) {
          plotBuf.forEach((b, i) => {
            const age = plotBuf.length - 1 - i;
            const alpha = [0.95, 0.5, 0.22][age] ?? 0.15;
            // The newest scan's plots appear as the sweep passes their bearing, like a real PPI.
            const shown = age === 0 && f.running && !reducedMotion ? b.plots.filter((p) => azimuthDeg(p.x, p.y) <= sweepDeg) : b.plots;
            drawPlots(ctx, view, shown, alpha, s.layers.truth);
          });
        }
        if (s.layers.adsb) drawAdsb(ctx, view, f.adsb);
        if (s.layers.truth) drawTruth(ctx, view, f.truth);

        const byId = new Map<number, Track>(f.tracks.map((t) => [t.id, t]));
        const highlight = new Set<number>(s.focus && now - s.focus.at < 4000 ? s.focus.ids : []);
        hits = drawTracks(ctx, view, f.tracks, {
          trails: s.layers.trails,
          predicted: s.layers.predicted,
          ellipses: s.layers.ellipses,
          selectedId: s.selectedId,
          highlight,
        });
        drawAlerts(ctx, view, f.alerts, byId, now);
        // Upgrade 4 operator tools.
        if (s.tool === "whatif" && s.toolTracks.length === 2) {
          const ta = byId.get(s.toolTracks[0]);
          const tb = byId.get(s.toolTracks[1]);
          if (ta && tb) drawWhatIf(ctx, view, ta, tb, closestApproach(ta, tb));
        }
        if (s.tool === "ruler") {
          const rb = s.toolPoints.length === 2 ? rangeBearing(s.toolPoints[0], s.toolPoints[1]) : null;
          drawRuler(ctx, view, s.toolPoints, rb ? `${(rb.range / 1000).toFixed(2)} km · ${rb.bearing.toFixed(0).padStart(3, "0")}°` : null);
        }
        const sel = s.selectedId !== null ? byId.get(s.selectedId) : undefined;
        const gateDrawn = sel ? drawGate(ctx, view, sel, f.plots) : false;
        canvas.dataset.gate = gateDrawn && sel ? String(sel.id) : "";
      }
      raf = requestAnimationFrame(frameLoop);
    };
    raf = requestAnimationFrame(frameLoop);

    const local = (e: MouseEvent | WheelEvent) => {
      const r = canvas.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top] as const;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const [x, y] = local(e);
      const base = makeView(w, h, useStore.getState().frame?.params.max_range ?? 15000).scale;
      const z = zoomAbout(view, x, y, e.deltaY < 0 ? 1.18 : 1 / 1.18, base);
      nav.zoom = z.zoom;
      nav.panX = z.panX;
      nav.panY = z.panY;
      focusAnim = null;
    };
    const onDown = (e: MouseEvent) => {
      drag = { x: e.clientX, y: e.clientY, panX: nav.panX, panY: nav.panY, moved: false };
    };
    const onMove = (e: MouseEvent) => {
      const [x, y] = local(e);
      const [wx, wy] = toWorld(view, x, y);
      if (readoutRef.current) {
        const r = Math.hypot(wx, wy);
        readoutRef.current.textContent = `RNG ${(r / 1000).toFixed(2)} km  BRG ${azimuthDeg(wx, wy).toFixed(0).padStart(3, "0")}°`;
      }
      if (!drag) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      nav.panX = drag.panX - dx / view.scale;
      nav.panY = drag.panY + dy / view.scale;
      focusAnim = null;
    };
    const onUp = (e: MouseEvent) => {
      const st = useStore.getState();
      if (drag && !drag.moved && st.tool === "ruler") {
        const [x, y] = local(e);
        st.addToolPoint(toWorld(view, x, y));
        drag = null;
        return;
      }
      if (drag && !drag.moved) {
        const [x, y] = local(e);
        let best: Hit | null = null;
        let bestD = 16;
        for (const hit of hits) {
          const d = Math.hypot(hit.sx - x, hit.sy - y);
          if (d < bestD) {
            bestD = d;
            best = hit;
          }
        }
        if (st.tool === "whatif" && best) st.addToolTrack(best.id);
        else useStore.getState().select(best ? best.id : null);
      }
      drag = null;
    };
    const onDbl = () => {
      nav.zoom = 1;
      nav.panX = 0;
      nav.panY = 0;
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("mousedown", onDown);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    canvas.addEventListener("dblclick", onDbl);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("mousedown", onDown);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      canvas.removeEventListener("dblclick", onDbl);
    };
  }, []);

  return (
    <div ref={wrapRef} className="relative h-full w-full overflow-hidden rounded-lg border border-ink-700 bg-ink-950">
      <canvas ref={canvasRef} data-testid="radar-canvas" className="block cursor-crosshair" aria-label="Radar scope showing plots, tracks and alerts" role="img" />
      <div ref={readoutRef} className="pointer-events-none absolute bottom-2 left-3 font-mono text-[11px] text-phosphor/70">
        RNG --  BRG --
      </div>
      <div className="pointer-events-none absolute bottom-2 right-3 font-mono text-[10px] text-slate-500">
        wheel zoom · drag pan · double-click reset
      </div>
    </div>
  );
}
