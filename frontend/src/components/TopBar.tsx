import { useState } from "react";
import { ImportDialog } from "./ImportDialog";
import { BarChart3, FileUp, Pause, Play, RotateCcw, SlidersHorizontal, StepForward, Radar } from "lucide-react";
import { api } from "../api";
import { replay } from "../replay/controller";
import { useStore } from "../store";
import { fmtTime } from "../format";

const SPEEDS = [1, 2, 4, 8];

export function TopBar() {
  const frame = useStore((s) => s.frame);
  const conn = useStore((s) => s.conn);
  const scenarios = useStore((s) => s.scenarios);
  const tab = useStore((s) => s.tab);
  const setTab = useStore((s) => s.setTab);
  const drawerOpen = useStore((s) => s.drawerOpen);
  const setDrawer = useStore((s) => s.setDrawer);
  const running = frame?.running ?? false;
  const speed = frame?.speed ?? 1;
  const replaying = frame?.mode === "replay";
  const imported = frame?.data_source === "imported";
  const importOn = useStore((s) => s.features.import_export === true);
  const [importOpen, setImportOpen] = useState(false);

  const connStyle =
    conn === "live" ? "text-phosphor" : conn === "mock" ? "text-caution" : conn === "connecting" ? "text-slate-400" : "text-warning";
  const connText = conn === "live" ? "LIVE" : conn === "mock" ? "MOCK" : conn === "connecting" ? "CONNECTING" : "OFFLINE";

  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-ink-700 bg-ink-900 px-4 py-2">
      <div className="flex items-center gap-2">
        <Radar className="h-6 w-6 text-phosphor" aria-hidden />
        <div className="leading-tight">
          <div className="font-mono text-[15px] font-bold tracking-[0.3em] text-slate-100">ORBITRON</div>
          <div className="text-[10px] uppercase tracking-[0.18em] text-slate-500">Airfield radar console</div>
        </div>
      </div>

      <nav className="flex rounded-md border border-ink-700 p-0.5 text-[12px]" aria-label="View">
        {(["live", "benchmark"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`flex items-center gap-1.5 rounded px-3 py-1 capitalize ${tab === t ? "bg-ink-700 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}
          >
            {t === "benchmark" ? <BarChart3 className="h-3.5 w-3.5" aria-hidden /> : <Radar className="h-3.5 w-3.5" aria-hidden />}
            {t}
          </button>
        ))}
      </nav>

      <select
        aria-label="Scenario"
        data-testid="scenario-select"
        value={frame?.scenario ?? ""}
        onChange={(e) => api.scenario(e.target.value, frame?.seed)}
        className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-[12px] text-slate-200 focus:outline-none focus:ring-1 focus:ring-phosphor/60"
      >
        {scenarios.map((s) => (
          <option key={s.name} value={s.name} title={s.description}>
            {s.title}
          </option>
        ))}
      </select>

      <div className="flex items-center gap-1">
        <IconBtn
          label={running ? "Pause (space)" : "Play (space)"}
          onClick={() => (replaying ? (running ? replay.pause() : replay.play()) : api.control(running ? "pause" : "play"))}
          primary
        >
          {running ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </IconBtn>
        <IconBtn label="Step one scan (S)" onClick={() => (replaying ? replay.step(1) : api.control("step"))}>
          <StepForward className="h-4 w-4" />
        </IconBtn>
        <IconBtn label="Reset scenario (R)" onClick={() => (replaying ? replay.seek(0) : api.control("reset"))}>
          <RotateCcw className="h-4 w-4" />
        </IconBtn>
        <div className="ml-1 flex rounded-md border border-ink-700 p-0.5" role="group" aria-label="Speed">
          {SPEEDS.map((sp) => (
            <button
              key={sp}
              onClick={() => api.control(null, sp)}
              className={`rounded px-2 py-0.5 font-mono text-[11px] ${speed === sp ? "bg-phosphor/20 text-phosphor" : "text-slate-400 hover:text-slate-200"}`}
            >
              {sp}x
            </button>
          ))}
        </div>
      </div>

      <div className="font-mono text-[12px] text-slate-300">
        <span className="text-slate-500">T+</span>
        {fmtTime(frame?.t ?? 0)}
        <span className="ml-3 text-slate-500">SCAN</span> {frame?.scan ?? 0}
      </div>

      <div className="ml-auto flex items-center gap-3">
        <span
          data-testid="sim-badge"
          className="rounded border border-caution/50 bg-caution/10 px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-caution"
          title={imported ? "Recorded data imported from CSV: no ground truth, truth-based metrics show N/A" : "All data is simulated with known ground truth so every number can be checked"}
        >
          {imported ? "IMPORTED DATA" : `SIMULATED DATA · SEED ${frame?.seed ?? "--"}`}
        </span>
        {importOn && !replaying && (
          <IconBtn label="Import CSV" onClick={() => setImportOpen(true)} testId="import-open">
            <FileUp className="h-4 w-4" />
            <span className="text-[12px]">Import</span>
          </IconBtn>
        )}
        {importOpen && <ImportDialog onClose={() => setImportOpen(false)} />}
        {replaying && (
          <span className="rounded border border-advisory/60 bg-advisory/15 px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-advisory">
            REPLAY
          </span>
        )}
        <span className={`flex items-center gap-1.5 font-mono text-[11px] font-semibold ${connStyle}`} data-testid="conn-status">
          <span className={`h-2 w-2 rounded-full bg-current ${conn === "live" ? "animate-pulseDot" : ""}`} />
          {connText}
        </span>
        <IconBtn label="Controls" onClick={() => setDrawer(!drawerOpen)} active={drawerOpen} testId="controls-toggle">
          <SlidersHorizontal className="h-4 w-4" />
          <span className="text-[12px]">Controls</span>
        </IconBtn>
      </div>
    </header>
  );
}

function IconBtn({
  label, onClick, children, primary, active, testId,
}: { label: string; onClick: () => void; children: React.ReactNode; primary?: boolean; active?: boolean; testId?: string }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      data-testid={testId}
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-md border px-2 py-1.5 transition-colors ${
        primary
          ? "border-phosphor/50 bg-phosphor/15 text-phosphor hover:bg-phosphor/25"
          : active
            ? "border-phosphor/50 bg-ink-700 text-slate-100"
            : "border-ink-700 bg-ink-850 text-slate-300 hover:bg-ink-800 hover:text-slate-100"
      }`}
    >
      {children}
    </button>
  );
}
