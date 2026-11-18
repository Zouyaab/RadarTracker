import { create } from "zustand";
import type { Frame, ScenarioInfo } from "./types";
import type { Tick } from "./replay/recording";

export type ConnState = "connecting" | "live" | "offline" | "mock";

export interface MetricPoint {
  scan: number;
  t: number;
  raw: number | null;
  track: number | null;
}

export interface Layers {
  raw: boolean;
  truth: boolean;
  ellipses: boolean;
  predicted: boolean;
  trails: boolean;
  adsb: boolean;
}

export interface FocusRequest {
  x: number;
  y: number;
  ids: number[];
  at: number;
}

export interface ReplayMeta {
  ticks: Tick[];
  source: "server" | "local";
  name: string;
}

export type ExplainTarget = { kind: "track"; id: number } | { kind: "alert"; id: string };

export type Tool = "none" | "whatif" | "ruler";

interface State {
  tool: Tool; // upgrade 4 operator tools
  toolTracks: number[];
  toolPoints: [number, number][];
  sound: "off" | "on" | "muted";
  setTool: (t: Tool) => void;
  addToolTrack: (id: number) => void;
  addToolPoint: (p: [number, number]) => void;
  setSound: (s: "off" | "on" | "muted") => void;
  explainTarget: ExplainTarget | null; // upgrade 3: the Why? drawer
  setExplain: (t: ExplainTarget | null) => void;
  features: Record<string, boolean>;
  localReplay: boolean; // a recording is playing in the browser; live WebSocket frames are ignored
  replayMeta: ReplayMeta | null;
  setFeatures: (f: Record<string, boolean>) => void;
  setLocalReplay: (on: boolean) => void;
  setReplayMeta: (m: ReplayMeta | null) => void;
  resetFrame: () => void;
  frame: Frame | null;
  frameAt: number; // performance.now() when the frame arrived (drives the sweep)
  conn: ConnState;
  history: MetricPoint[];
  scenarios: ScenarioInfo[];
  layers: Layers;
  selectedId: number | null;
  focus: FocusRequest | null;
  tab: "live" | "benchmark";
  drawerOpen: boolean;
  toast: string | null;
  ingest: (f: Frame) => void;
  setConn: (c: ConnState) => void;
  setScenarios: (s: ScenarioInfo[]) => void;
  toggleLayer: (k: keyof Layers) => void;
  select: (id: number | null) => void;
  focusOn: (x: number, y: number, ids: number[]) => void;
  setTab: (t: "live" | "benchmark") => void;
  setDrawer: (open: boolean) => void;
  showToast: (msg: string | null) => void;
}

export const HISTORY_LEN = 100;

/** Pure reducer for metric history so it can be unit tested. */
export function appendHistory(history: MetricPoint[], f: Frame): MetricPoint[] {
  const last = history[history.length - 1];
  if (last && f.scan <= last.scan) {
    // Reset, scenario change or replayed frame: start a fresh series.
    if (f.scan < last.scan) return [point(f)];
    return history;
  }
  const next = [...history, point(f)];
  return next.length > HISTORY_LEN ? next.slice(next.length - HISTORY_LEN) : next;
}

function point(f: Frame): MetricPoint {
  return { scan: f.scan, t: f.t, raw: f.metrics.window.rmse_raw_m, track: f.metrics.window.rmse_track_m };
}

export const useStore = create<State>((set) => ({
  tool: "none",
  toolTracks: [],
  toolPoints: [],
  sound: "off",
  setTool: (tool) => set({ tool, toolTracks: [], toolPoints: [] }),
  addToolTrack: (id) => set((s) => ({ toolTracks: s.toolTracks.length >= 2 ? [id] : s.toolTracks.includes(id) ? s.toolTracks : [...s.toolTracks, id] })),
  addToolPoint: (p) => set((s) => ({ toolPoints: s.toolPoints.length >= 2 ? [p] : [...s.toolPoints, p] })),
  setSound: (sound) => set({ sound }),
  explainTarget: null,
  setExplain: (explainTarget) =>
    set(explainTarget?.kind === "track" ? { explainTarget, selectedId: explainTarget.id } : { explainTarget }),
  features: {},
  localReplay: false,
  replayMeta: null,
  setFeatures: (features) => set({ features }),
  setLocalReplay: (localReplay) => set({ localReplay }),
  setReplayMeta: (replayMeta) => set({ replayMeta }),
  resetFrame: () => set({ frame: null, history: [] }),
  frame: null,
  frameAt: 0,
  conn: "connecting",
  history: [],
  scenarios: [],
  layers: { raw: true, truth: false, ellipses: false, predicted: true, trails: true, adsb: false },
  selectedId: null,
  focus: null,
  tab: "live",
  drawerOpen: false,
  toast: null,
  ingest: (f) =>
    set((s) => {
      const scenarioChanged = s.frame !== null && (s.frame.scenario !== f.scenario || s.frame.seed !== f.seed);
      const newScan = s.frame === null || f.scan !== s.frame.scan || scenarioChanged;
      const keepSel = s.selectedId !== null && f.tracks.some((t) => t.id === s.selectedId);
      return {
        frame: f,
        frameAt: newScan ? performance.now() : s.frameAt,
        history: scenarioChanged ? [point(f)] : appendHistory(s.history, f),
        selectedId: keepSel ? s.selectedId : null,
      };
    }),
  setConn: (conn) => set({ conn }),
  setScenarios: (scenarios) => set({ scenarios }),
  toggleLayer: (k) => set((s) => ({ layers: { ...s.layers, [k]: !s.layers[k] } })),
  select: (selectedId) => set({ selectedId }),
  focusOn: (x, y, ids) => set({ focus: { x, y, ids, at: performance.now() }, selectedId: ids[0] ?? null }),
  setTab: (tab) => set({ tab }),
  setDrawer: (drawerOpen) => set({ drawerOpen }),
  showToast: (toast) => set({ toast }),
}));
