import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Panel } from "./ui";

interface Row {
  targets: number;
  pregate: boolean;
  tracker_ms_mean: number;
  tracker_ms_p95: number;
  scan_memory_mb: number;
  rmse_track_m: number | null;
  id_swaps: number;
}
interface Scale {
  generated: string;
  budget_ms: number;
  rows: Row[];
}

/** Upgrade 6: targets vs milliseconds per scan, with the 2 s scan period as the real-time budget. */
export function ScaleChart() {
  const [res, setRes] = useState<Scale | null>(null);
  useEffect(() => {
    fetch("/api/benchmark/scale")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setRes(d as Scale | null))
      .catch(() => setRes(null));
  }, []);
  if (!res) return null;
  const sizes = [...new Set(res.rows.map((r) => r.targets))].sort((a, b) => a - b);
  const data = sizes.map((n) => ({
    targets: n,
    pregate: res.rows.find((r) => r.targets === n && r.pregate)?.tracker_ms_mean,
    naive: res.rows.find((r) => r.targets === n && !r.pregate)?.tracker_ms_mean,
  }));
  return (
    <Panel title={`Scalability: milliseconds per scan vs targets (measured ${res.generated.replace("T", " ")})`}>
      <div className="grid gap-3 p-2 lg:grid-cols-[2fr_1fr]" data-testid="scale-chart">
        <div className="h-[260px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#14294a" strokeDasharray="2 4" />
              <XAxis dataKey="targets" scale="log" domain={["auto", "auto"]} type="number" ticks={sizes} tick={{ fill: "#94a3b8", fontSize: 10 }} stroke="#14294a" />
              <YAxis scale="log" domain={[10, "auto"]} type="number" allowDataOverflow tick={{ fill: "#64748b", fontSize: 10 }} stroke="#14294a" />
              <Tooltip contentStyle={{ background: "#071122", border: "1px solid #1d3863", fontSize: 11 }} formatter={(v) => (typeof v === "number" ? `${v.toFixed(0)} ms` : "--")} />
              <Legend wrapperStyle={{ fontSize: 10 }} />
              <ReferenceLine y={res.budget_ms} stroke="#ff3b5c" strokeDasharray="4 4" label={{ value: "2 s scan = real-time budget", fill: "#ff3b5c", fontSize: 10, position: "insideTopLeft" }} />
              <Line dataKey="pregate" name="With KD-tree pre-gating" stroke="#3df58f" strokeWidth={2} isAnimationActive={false} />
              <Line dataKey="naive" name="Naive full cost matrix" stroke="#ffb020" strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <table className="h-fit w-full font-mono text-[11px]">
          <thead className="text-[10px] uppercase text-slate-500">
            <tr><th className="text-left">Targets</th><th className="text-right">Pre-gate ms (p95)</th><th className="text-right">Naive ms</th><th className="text-right">MB</th></tr>
          </thead>
          <tbody>
            {sizes.map((n) => {
              const p = res.rows.find((r) => r.targets === n && r.pregate)!;
              const q = res.rows.find((r) => r.targets === n && !r.pregate)!;
              return (
                <tr key={n} className="border-t border-ink-800 text-slate-300">
                  <td>{n}</td>
                  <td className={`text-right ${p.tracker_ms_mean > res.budget_ms ? "text-warning" : "text-phosphor"}`}>{p.tracker_ms_mean.toFixed(0)} ({p.tracker_ms_p95.toFixed(0)})</td>
                  <td className="text-right">{q.tracker_ms_mean.toFixed(0)}</td>
                  <td className="text-right">{p.scan_memory_mb}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="px-3 pb-2 text-[10px] text-slate-500">Tracking + fusion + conflict detection per scan, single Python process. Pre-gating gives identical tracks (tested); it pays off at large sizes.</p>
    </Panel>
  );
}
