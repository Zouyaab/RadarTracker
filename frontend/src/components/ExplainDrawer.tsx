import { X } from "lucide-react";
import { useStore } from "../store";
import type { TrackQuality } from "../types";
import { ClassBadge } from "./ui";

const LEVEL_COL = { GOOD: "text-phosphor", FAIR: "text-caution", POOR: "text-warning" } as const;

/** Upgrade 3: why does the system believe what it shows? Built only from numbers in the frame. */
export function ExplainDrawer() {
  const target = useStore((s) => s.explainTarget);
  const setExplain = useStore((s) => s.setExplain);
  const track = useStore((s) => (s.explainTarget?.kind === "track" ? s.frame?.tracks.find((t) => t.id === s.explainTarget!.id) ?? null : null));
  const alert = useStore((s) => (s.explainTarget?.kind === "alert" ? s.frame?.alerts.find((a) => a.id === s.explainTarget!.id) ?? null : null));
  if (!target) return null;

  return (
    <aside className="absolute inset-0 z-30 flex flex-col overflow-hidden rounded-lg border border-advisory/50 bg-ink-900 shadow-2xl" data-testid="explain-drawer">
      <header className="flex items-center justify-between border-b border-ink-700 px-3 py-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-advisory">
          Why? {target.kind === "track" ? `Track T${target.id}` : `Alert ${target.id}`}
        </h2>
        <button aria-label="Close explanation" onClick={() => setExplain(null)} className="text-slate-400 hover:text-white">
          <X className="h-4 w-4" />
        </button>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-[12px]">
        {target.kind === "track" && !track && <p className="text-slate-500">This track no longer exists (deleted or replay moved on).</p>}
        {track && (
          <>
            <div className="flex items-center gap-2">
              <ClassBadge klass={track.klass} />
              <span className="font-mono text-slate-300">{track.icao ?? "no ADS-B"}</span>
              <span className="ml-auto font-mono text-[10px] uppercase text-slate-500">{track.status}</span>
            </div>
            {track.explain ? (
              <ul className="list-disc space-y-1 pl-4 text-slate-200" data-testid="explain-reasons">
                {track.explain.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-500">No explanation in this frame (explain feature off or an older recording).</p>
            )}
            {track.quality && <QualityBreakdown q={track.quality} />}
            {track.explain && (
              <div>
                <div className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">
                  Gate test this scan (d² = squared Mahalanobis distance, gate {track.explain.gate})
                </div>
                <table className="w-full font-mono text-[11px]">
                  <thead className="text-[10px] text-slate-500">
                    <tr><th className="text-left">Plot</th><th className="text-right">d²</th><th className="text-right">Result</th></tr>
                  </thead>
                  <tbody>
                    {track.explain.candidates.map((c) => (
                      <tr key={c.plot_id} className="border-t border-ink-800">
                        <td>P{c.plot_id}{c.plot_id === track.explain!.last_plot_id ? " ✓" : ""}</td>
                        <td className="text-right">{c.d2.toFixed(2)}</td>
                        <td className={`text-right ${c.inside ? "text-phosphor" : "text-warning"}`}>{c.inside ? "inside" : "outside"}</td>
                      </tr>
                    ))}
                    {track.explain.candidates.length === 0 && (
                      <tr><td colSpan={3} className="text-slate-500">No plots to test.</td></tr>
                    )}
                  </tbody>
                </table>
                <div className="mt-1.5 font-mono text-[11px] text-slate-300">
                  ADS-B: {track.explain.adsb_sigma === null ? "no report in range" : `${track.explain.adsb_near} at ${track.explain.adsb_sigma.toFixed(1)} σ`}
                </div>
                <p className="mt-1 text-[10px] text-slate-500">On the scope: the 99% gate ellipse around the predicted position; plots inside are green, outside red.</p>
              </div>
            )}
          </>
        )}
        {target.kind === "alert" && !alert && <p className="text-slate-500">This alert has cleared.</p>}
        {alert && (
          <>
            <p className="text-slate-200" data-testid="explain-alert-reason">{alert.explain?.reason ?? alert.message}</p>
            {alert.explain?.cpa_m !== undefined && (
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px]">
                <dt className="text-slate-500">Closest approach</dt><dd>{alert.explain.cpa_m?.toFixed(0)} m</dd>
                <dt className="text-slate-500">Time to it</dt><dd>{alert.explain.tcpa_s?.toFixed(0)} s</dd>
                <dt className="text-slate-500">Probability</dt><dd>{((alert.explain.prob ?? 0) * 100).toFixed(0)}% of {alert.explain.samples} samples</dd>
                <dt className="text-slate-500">Separation minimum</dt><dd>{alert.explain.separation_m} m</dd>
                <dt className="text-slate-500">Rule for {alert.level}</dt>
                <dd>&lt; {alert.explain.rule?.tcpa_below_s} s and &gt; {((alert.explain.rule?.prob_above ?? 0) * 100).toFixed(0)}%</dd>
              </dl>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

function QualityBreakdown({ q }: { q: TrackQuality }) {
  const rows = [
    { label: `Hits ${q.hits}/${q.window}`, v: q.hit_ratio, w: q.weights.hit },
    { label: `NIS ${q.nis_mean ?? "--"}${q.nis_bounds ? ` in [${q.nis_bounds[0]}, ${q.nis_bounds[1]}]` : ""}`, v: q.nis_score, w: q.weights.nis },
    { label: `σ ${q.sigma_m} m`, v: q.sigma_score, w: q.weights.sigma },
    { label: `Age ${q.age_s.toFixed(0)} s`, v: q.age_score, w: q.weights.age },
  ];
  return (
    <div data-testid="quality-breakdown">
      <div className="mb-1 flex items-baseline justify-between">
        <span className="text-[10px] uppercase tracking-wider text-slate-500">Track quality</span>
        <span className={`font-mono text-[15px] font-bold ${LEVEL_COL[q.level]}`}>{q.score.toFixed(0)} {q.level}</span>
      </div>
      {rows.map((r) => (
        <div key={r.label} className="mb-1 flex items-center gap-2">
          <span className="w-40 shrink-0 truncate font-mono text-[10px] text-slate-400" title={r.label}>{r.label}</span>
          <div className="h-1.5 flex-1 overflow-hidden rounded bg-ink-700">
            <div className="h-full bg-advisory" style={{ width: `${r.v * 100}%` }} />
          </div>
          <span className="w-12 text-right font-mono text-[10px] text-slate-500">×{r.w}</span>
        </div>
      ))}
    </div>
  );
}
