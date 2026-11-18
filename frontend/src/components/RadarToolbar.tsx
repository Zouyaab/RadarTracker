import { useState } from "react";
import { GitCompareArrows, ListChecks, Ruler, Volume2, VolumeX } from "lucide-react";
import { alertSound } from "../audio";
import { useStore } from "../store";
import { closestApproach, rangeBearing } from "../ops";
import { AlertLog } from "./AlertLog";

/** Upgrade 4: operator tools over the scope (what-if, ruler, sound, alert log). */
export function RadarToolbar() {
  const corridorsOn = useStore((s) => s.features.corridors === true);
  const tool = useStore((s) => s.tool);
  const setTool = useStore((s) => s.setTool);
  const sound = useStore((s) => s.sound);
  const setSound = useStore((s) => s.setSound);
  const toolTracks = useStore((s) => s.toolTracks);
  const toolPoints = useStore((s) => s.toolPoints);
  const tracks = useStore((s) => s.frame?.tracks);
  const [logOpen, setLogOpen] = useState(false);
  if (!corridorsOn) return null;

  let readout = "";
  if (tool === "whatif") {
    const a = tracks?.find((t) => t.id === toolTracks[0]);
    const b = tracks?.find((t) => t.id === toolTracks[1]);
    if (a && b) {
      const r = closestApproach(a, b);
      readout = `T${a.id} / T${b.id}: closest approach ${Math.round(r.cpa)} m in ${Math.round(r.tcpa)} s`;
    } else readout = `Click two tracks (${toolTracks.length}/2)`;
  } else if (tool === "ruler") {
    readout = toolPoints.length === 2
      ? (() => {
          const r = rangeBearing(toolPoints[0], toolPoints[1]);
          return `${(r.range / 1000).toFixed(2)} km, bearing ${r.bearing.toFixed(0).padStart(3, "0")}°`;
        })()
      : `Click two points (${toolPoints.length}/2)`;
  }

  const btn = (active: boolean) =>
    `flex items-center gap-1 rounded border px-2 py-1 text-[11px] ${active ? "border-caution/70 bg-caution/15 text-caution" : "border-ink-600 bg-ink-900/90 text-slate-300 hover:bg-ink-800"}`;

  return (
    <>
      <div className="absolute left-2 top-2 z-10 flex flex-wrap items-center gap-1.5" data-testid="radar-toolbar">
        <button className={btn(tool === "whatif")} onClick={() => setTool(tool === "whatif" ? "none" : "whatif")} data-testid="tool-whatif">
          <GitCompareArrows className="h-3.5 w-3.5" aria-hidden /> What-if
        </button>
        <button className={btn(tool === "ruler")} onClick={() => setTool(tool === "ruler" ? "none" : "ruler")} data-testid="tool-ruler">
          <Ruler className="h-3.5 w-3.5" aria-hidden /> Ruler
        </button>
        <button
          className={btn(sound === "on")}
          data-testid="sound-toggle"
          onClick={() => {
            if (sound === "off") {
              alertSound.enable();
              alertSound.setMuted(false);
              setSound("on");
            } else {
              const muted = sound === "on";
              alertSound.setMuted(muted);
              setSound(muted ? "muted" : "on");
            }
          }}
        >
          {sound === "on" ? <Volume2 className="h-3.5 w-3.5" aria-hidden /> : <VolumeX className="h-3.5 w-3.5" aria-hidden />}
          {sound === "off" ? "Enable sound" : sound === "on" ? "Sound on" : "Muted"}
        </button>
        <button className={btn(logOpen)} onClick={() => setLogOpen(!logOpen)} data-testid="alert-log-toggle">
          <ListChecks className="h-3.5 w-3.5" aria-hidden /> Alert log
        </button>
        {readout && <span className="rounded bg-ink-900/90 px-2 py-1 font-mono text-[11px] text-caution" data-testid="tool-readout">{readout}</span>}
      </div>
      {logOpen && <AlertLog onClose={() => setLogOpen(false)} />}
    </>
  );
}
