import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useStore } from "../store";
import { fmt, pct } from "../format";
import { Panel } from "./ui";
import { CalibrationCard } from "./CalibrationCard";

export function ProofPanel() {
  const frame = useStore((s) => s.frame);
  const history = useStore((s) => s.history);
  const [scope, setScope] = useState<"window" | "total">("window");
  const m0 = frame?.metrics;
  const m = m0 ? (scope === "window" ? m0.window : m0) : null;

  const toggle = (
    <div className="flex rounded border border-ink-700 p-0.5 text-[10px]" role="group" aria-label="Metric scope">
      {(["window", "total"] as const).map((k) => (
        <button
          key={k}
          onClick={() => setScope(k)}
          className={`rounded px-1.5 py-0.5 font-mono ${scope === k ? "bg-ink-700 text-slate-100" : "text-slate-500"}`}
        >
          {k === "window" ? "LAST 50" : "ALL"}
        </button>
      ))}
    </div>
  );

  return (
    <Panel title="Proof in numbers" right={toggle} className="h-full">
      <div className="flex h-full flex-col gap-2 overflow-y-auto p-2.5">
        {/* Headline: the demo criterion. Error versus ground truth, raw radar vs our tracker. */}
        <div className="rounded-md border border-phosphor/30 bg-phosphor/[0.06] p-3" data-testid="headline-card">
          <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-phosphor/80">Position error vs ground truth</div>
          <div className="mt-1.5 flex items-end gap-3 font-mono">
            <div>
              <div className="text-[10px] text-slate-500">RAW RADAR</div>
              <div className="text-[22px] leading-none text-slate-300" data-testid="rmse-raw">{fmt(m?.rmse_raw_m, 1)}<span className="text-xs text-slate-500"> m</span></div>
            </div>
            <div className="pb-1 text-slate-600">→</div>
            <div>
              <div className="text-[10px] text-slate-500">ORBITRON</div>
              <div className="text-[22px] leading-none text-phosphor" data-testid="rmse-track">{fmt(m?.rmse_track_m, 1)}<span className="text-xs text-slate-500"> m</span></div>
            </div>
            <div className="ml-auto text-right">
              <div className="text-[10px] text-slate-500">BETTER</div>
              <div className="text-[26px] font-bold leading-none text-phosphor" data-testid="improvement">{fmt(m?.improvement_pct, 0, "%")}</div>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Stat label="Dark targets found" value={m ? `${m.dark_detected}/${m.dark_total}` : "--"} tone="dark" sub={m?.dark_delay_s != null ? `in ${m.dark_delay_s.toFixed(0)} s avg` : "no ADS-B, radar only"} />
          <Stat label="ID swaps" value={fmt(m?.id_swaps)} tone={m && m.id_swaps > 0 ? "warn" : "good"} sub="crossing targets" />
          <Stat label="False tracks" value={fmt(m?.false_tracks)} tone={m && m.false_tracks > 0 ? "warn" : "good"} sub="ghosts from clutter" testId="false-tracks" />
          <Stat label="Track losses" value={fmt(m?.track_losses)} tone={m && m.track_losses > 0 ? "warn" : "good"} sub="real target dropped" />
          <Stat label="Detection rate" value={pct(m?.detection_rate)} sub={`Pd setting ${pct(frame?.params.pd)}`} testId="detection-rate" />
          <Stat label="Tracker time" value={fmt(m0?.tracker_ms, 1, " ms")} sub={`${m0?.confirmed_tracks ?? 0} tracks / scan`} />
          <Stat label="MOTA" value={m?.mota != null ? m.mota.toFixed(2) : "--"} sub="1 − (miss + false + ID switch) / objects" testId="mota" />
          <Stat label="IDF1" value={m0?.idf1 != null ? m0.idf1.toFixed(2) : "--"} sub="identity F1, whole run" testId="idf1" />
        </div>

        <div className="min-h-[150px] flex-1 rounded-md border border-ink-700 bg-ink-950/60 p-2">
          <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-[0.12em] text-slate-500">
            <span>Error, rolling 50 scans (m)</span>
            <span className="font-mono normal-case tracking-normal">{history.length} scans</span>
          </div>
          <div className="h-[calc(100%-18px)] min-h-[120px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history} margin={{ top: 4, right: 6, bottom: 0, left: -18 }}>
                <CartesianGrid stroke="#14294a" strokeDasharray="2 4" />
                <XAxis dataKey="t" tick={{ fill: "#64748b", fontSize: 10 }} tickFormatter={(v: number) => `${Math.round(v)}s`} stroke="#14294a" />
                <YAxis tick={{ fill: "#64748b", fontSize: 10 }} stroke="#14294a" domain={[0, "auto"]} />
                <Tooltip
                  contentStyle={{ background: "#071122", border: "1px solid #1d3863", fontSize: 11, fontFamily: "JetBrains Mono" }}
                  labelFormatter={(v) => `t = ${v} s`}
                  formatter={(v) => (typeof v === "number" ? `${v.toFixed(1)} m` : "--")}
                />
                <Legend wrapperStyle={{ fontSize: 10 }} iconSize={8} />
                <Line type="monotone" dataKey="raw" name="Raw radar" stroke="#8b9ab3" dot={false} strokeWidth={1.5} isAnimationActive={false} connectNulls />
                <Line type="monotone" dataKey="track" name="Orbitron" stroke="#3df58f" dot={false} strokeWidth={2} isAnimationActive={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        {frame?.consistency && (
          <div className="rounded-md border border-caution/40 bg-caution/5 p-2.5" data-testid="consistency-card">
            <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-caution">Imported data: no ground truth</div>
            <p className="mt-0.5 text-[10px] text-slate-400">Truth-based numbers above show N/A. Consistency checks instead:</p>
            <dl className="mt-1 grid grid-cols-2 gap-1 font-mono text-[11px]">
              <dt className="text-slate-500">Mean NIS (ideal 2.0)</dt><dd className="text-slate-200">{frame.consistency.mean_nis ?? "--"}</dd>
              <dt className="text-slate-500">Mean track lifetime</dt><dd className="text-slate-200">{frame.consistency.mean_track_lifetime_s ?? "--"} s</dd>
              <dt className="text-slate-500">Fragmented tracks</dt><dd className="text-slate-200">{frame.consistency.fragmented_tracks}</dd>
              <dt className="text-slate-500">Confirmed now</dt><dd className="text-slate-200">{frame.consistency.confirmed_tracks}</dd>
            </dl>
          </div>
        )}
        <CalibrationCard />
        <p className="text-[10px] leading-snug text-slate-500">
          Every number is computed live against simulated ground truth (seed {frame?.seed ?? "--"}), so any run can be reproduced exactly.
        </p>
      </div>
    </Panel>
  );
}

function Stat({ label, value, sub, tone, testId }: { label: string; value: string; sub?: string; tone?: "good" | "warn" | "dark"; testId?: string }) {
  const col = tone === "good" ? "text-phosphor" : tone === "warn" ? "text-caution" : tone === "dark" ? "text-dark" : "text-slate-100";
  return (
    <div className="rounded-md border border-ink-700 bg-ink-850 px-2.5 py-2" data-testid={testId}>
      <div className="text-[10px] uppercase tracking-[0.1em] text-slate-500">{label}</div>
      <div className={`font-mono text-[20px] font-semibold leading-tight ${col}`}>{value}</div>
      {sub && <div className="truncate text-[10px] text-slate-500">{sub}</div>}
    </div>
  );
}
