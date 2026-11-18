import { useEffect } from "react";
import { api } from "./api";
import { RadarScope } from "./canvas/RadarScope";
import { AlertsPanel } from "./components/AlertsPanel";
import { BenchmarkTab } from "./components/BenchmarkTab";
import { ControlsDrawer } from "./components/ControlsDrawer";
import { Legend } from "./components/Legend";
import { ProofPanel } from "./components/ProofPanel";
import { ConnectionOverlay, Toast } from "./components/Toast";
import { TopBar } from "./components/TopBar";
import { TrackDetail } from "./components/TrackDetail";
import { TrackTable } from "./components/TrackTable";
import { Timeline } from "./components/Timeline";
import { ExplainDrawer } from "./components/ExplainDrawer";
import { RadarToolbar } from "./components/RadarToolbar";
import { replay } from "./replay/controller";
import { startStream } from "./net/stream";
import { useStore } from "./store";

export default function App() {
  const tab = useStore((s) => s.tab);
  const setScenarios = useStore((s) => s.setScenarios);

  useEffect(() => {
    const stop = startStream();
    api.scenarios().then((s) => s && setScenarios(s));
    fetch("/api/features")
      .then((r) => (r.ok ? r.json() : {}))
      .then((f) => useStore.getState().setFeatures(f as Record<string, boolean>))
      .catch(() => undefined);
    return stop;
  }, [setScenarios]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      const s = useStore.getState();
      const running = s.frame?.running ?? false;
      const replaying = s.frame?.mode === "replay";
      switch (e.key.toLowerCase()) {
        case " ":
          e.preventDefault();
          if (replaying) {
            if (running) replay.pause();
            else replay.play();
          } else void api.control(running ? "pause" : "play");
          break;
        case "s":
          void api.control("step");
          break;
        case "r":
          void api.control("reset");
          break;
        case "t":
          s.toggleLayer("truth");
          break;
        case "e":
          s.toggleLayer("ellipses");
          break;
        case "c":
          s.setDrawer(!s.drawerOpen);
          break;
        case "1":
          void api.control(null, 1);
          break;
        case "2":
          void api.control(null, 2);
          break;
        case "3":
          void api.control(null, 4);
          break;
        case "escape":
          s.setExplain(null);
          s.select(null);
          s.setDrawer(false);
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="flex h-full min-h-[640px] flex-col">
      <TopBar />
      {tab === "live" ? (
        <main className="grid min-h-0 flex-1 grid-cols-[minmax(260px,300px)_minmax(0,1fr)_minmax(300px,360px)] gap-2.5 p-2.5">
          <ProofPanel />
          <div className="relative flex min-h-0 min-w-0 flex-col gap-1.5">
            <div className="relative min-h-0 flex-1">
              <RadarScope />
              <RadarToolbar />
              <ConnectionOverlay />
              <ControlsDrawer />
            </div>
            <Legend />
          </div>
          <div className="relative grid min-h-0 grid-rows-[minmax(120px,1fr)_minmax(140px,1.2fr)_auto] gap-2.5">
            <AlertsPanel />
            <TrackTable />
            <TrackDetail />
            <ExplainDrawer />
          </div>
        </main>
      ) : (
        <BenchmarkTab />
      )}
      {tab === "live" && <Timeline />}
      <Toast />
    </div>
  );
}
