import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ErrorBar, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { FileDown, Play, RefreshCw } from "lucide-react";
import { MOCK } from "../net/stream";
import { METHOD_COLORS, bestMethod, chartRows, type BenchmarkResults } from "../benchmark";
import { Panel } from "./ui";
import { ScaleChart } from "./ScaleChart";

type Status = { running: boolean; done: number; total: number; error: string | null };

export function BenchmarkTab() {
  const [res, setRes] = useState<BenchmarkResults | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (MOCK) {
      setMsg("The benchmark needs the Python backend (it is not available in mock mode).");
      return;
    }
    try {
      const r = await fetch("/api/benchmark");
      if (r.status === 404) {
        setRes(null);
        setMsg("No benchmark has been run yet. Press Run benchmark (about a minute on a laptop).");
        return;
      }
      setRes((await r.json()) as BenchmarkResults);
      setMsg(null);
    } catch {
      setMsg("Can't reach the Orbitron server.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!status?.running) return;
    const t = window.setInterval(async () => {
      const s = (await (await fetch("/api/benchmark/status")).json()) as Status;
      setStatus(s);
      if (!s.running) {
        window.clearInterval(t);
        if (s.error) setMsg(`Benchmark failed: ${s.error}`);
        void load();
      }
    }, 700);
    return () => window.clearInterval(t);
  }, [status?.running, load]);

  const run = async () => {
    const r = await fetch("/api/benchmark/run?seeds=20&scans=60", { method: "POST" });
    if (r.ok) setStatus((await r.json()) as Status);
    else setMsg(`Could not start: ${(await r.json().catch(() => ({}))).detail ?? r.status}`);
  };

  const methods = res?.methods.map((m) => m.id) ?? [];
  const label = (id: string) => res?.methods.find((m) => m.id === id)?.label ?? id;

  return (
    <main className="min-h-0 flex-1 overflow-y-auto p-3" data-testid="benchmark-tab">
      <div className="mx-auto flex max-w-[1500px] flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-[300px] flex-1 rounded-lg border border-phosphor/30 bg-phosphor/[0.06] p-3">
            <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-phosphor/80">Monte Carlo benchmark, generated from the numbers</div>
            <p className="mt-1 text-[15px] leading-snug text-slate-100" data-testid="bench-headline">{res?.headline ?? msg ?? "Loading…"}</p>
            {res && (
              <p className="mt-1 font-mono text-[11px] text-slate-500">
                {res.scenarios.length} scenarios × {res.seeds.length} seeds × {res.scans_per_run} scans ({res.scans_per_run * res.scan_period_s} s each) ·
                run {res.generated.replace("T", " ")} · commit {res.git_commit ?? "uncommitted"} · {res.runtime_s} s on {res.workers} cores
              </p>
            )}
          </div>
          <div className="flex flex-col gap-2">
            <button
              onClick={run}
              disabled={status?.running}
              className="flex items-center justify-center gap-2 rounded-md border border-phosphor/50 bg-phosphor/15 px-4 py-2 text-[12px] font-semibold text-phosphor hover:bg-phosphor/25 disabled:opacity-60"
            >
              {status?.running ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {status?.running ? `Running ${status.done}/${status.total || "…"}` : "Run benchmark"}
            </button>
            <a
              href="/api/report"
              target="_blank"
              rel="noreferrer"
              className={`flex items-center justify-center gap-2 rounded-md border border-ink-600 px-4 py-2 text-[12px] text-slate-300 hover:bg-ink-800 ${res ? "" : "pointer-events-none opacity-50"}`}
            >
              <FileDown className="h-4 w-4" /> Open HTML report
            </a>
          </div>
        </div>

        {res && (
          <>
            <div className="grid gap-3 lg:grid-cols-3">
              <ChartCard title="Position error vs truth (m, lower is better)" res={res} metric="rmse_m" methods={methods} label={label} />
              <ChartCard title="ID swaps per run (lower is better)" res={res} metric="id_swaps" methods={methods.filter((m) => m !== "raw")} label={label} />
              <ChartCard title="False tracks per 100 scans (lower is better)" res={res} metric="false_tracks_per_100" methods={methods.filter((m) => m !== "raw")} label={label} />
            </div>
            <ScaleChart />
            <Panel title="All results, mean ± 95% confidence interval (best per scenario highlighted)">
              <div className="overflow-x-auto">
                <table className="w-full text-[12px]">
                  <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-2 py-1.5 text-left font-medium">Scenario</th>
                      <th className="px-2 py-1.5 text-left font-medium">Method</th>
                      {res.metrics.map((k) => (
                        <th key={k.id} className="px-2 py-1.5 text-right font-medium">
                          {k.label}
                          {k.unit ? ` (${k.unit})` : ""}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="font-mono">
                    {res.scenarios.map((s) =>
                      methods.map((m, i) => (
                        <tr key={`${s}-${m}`} className={`${i === 0 ? "border-t-2 border-ink-600" : "border-t border-ink-800"}`}>
                          <td className="px-2 py-1 font-sans text-slate-300">{i === 0 ? s.replace(/_/g, " ") : ""}</td>
                          <td className="px-2 py-1 font-sans" style={{ color: METHOD_COLORS[m] }}>{label(m)}</td>
                          {res.metrics.map((k) => {
                            const st = res.results[s]?.[m]?.[k.id];
                            const best = bestMethod(res, s, k.id, k.better) === m;
                            return (
                              <td key={k.id} className={`px-2 py-1 text-right ${best ? "font-semibold text-phosphor" : "text-slate-300"}`}>
                                {st?.mean === null || st?.mean === undefined ? (
                                  <span className="text-slate-600">--</span>
                                ) : (
                                  <>
                                    {st.mean.toFixed(k.id === "rmse_m" || k.id === "warning_lead_s" || k.id === "dark_recall" ? 1 : 2)}
                                    {st.ci !== null && <span className="text-[10px] text-slate-500"> ±{st.ci.toFixed(1)}</span>}
                                  </>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
              <p className="px-3 pb-2 pt-1 text-[11px] text-slate-500">
                Every method sees the identical radar plots for a given scenario and seed. Warning lead is measured where two targets truly pass inside 500 m at t = 60 s.
                Dark recall needs ADS-B fusion, so only the full system reports it.
              </p>
            </Panel>
          </>
        )}
      </div>
    </main>
  );
}

function ChartCard({ title, res, metric, methods, label }: { title: string; res: BenchmarkResults; metric: string; methods: string[]; label: (id: string) => string }) {
  const rows = chartRows(res, metric, methods).map((row) => {
    const out: Record<string, unknown> = { ...row };
    for (const m of methods) {
      const s = res.results[String(row.key)]?.[m]?.[metric];
      // Asymmetric bars: a count can't go below zero, so clip the lower half of the interval.
      out[`${m}_ci`] = s?.mean != null && s.ci != null ? [Math.min(s.ci, s.mean), s.ci] : [0, 0];
    }
    return out;
  });
  return (
    <Panel title={title}>
      <div className="h-[260px] p-2">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="#14294a" strokeDasharray="2 4" vertical={false} />
            <XAxis dataKey="scenario" tick={{ fill: "#94a3b8", fontSize: 10 }} stroke="#14294a" interval={0} />
            <YAxis tick={{ fill: "#64748b", fontSize: 10 }} stroke="#14294a" domain={[0, "auto"]} />
            <Tooltip
              cursor={{ fill: "rgba(255,255,255,0.04)" }}
              contentStyle={{ background: "#071122", border: "1px solid #1d3863", fontSize: 11, fontFamily: "JetBrains Mono" }}
              formatter={(v, name) => [typeof v === "number" ? v.toFixed(2) : "--", label(String(name))]}
            />
            <Legend wrapperStyle={{ fontSize: 10 }} iconSize={8} formatter={(v) => label(String(v))} />
            {methods.map((m) => (
              <Bar key={m} dataKey={m} fill={METHOD_COLORS[m]} radius={[2, 2, 0, 0]} isAnimationActive={false}>
                <ErrorBar dataKey={`${m}_ci`} stroke="#cbd5e1" strokeWidth={1} width={3} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}
