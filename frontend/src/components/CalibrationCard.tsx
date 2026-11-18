import { useState } from "react";
import { Crosshair, ShieldAlert } from "lucide-react";
import { api } from "../api";
import { useStore } from "../store";
import { Toggle } from "./ui";

interface Compare {
  off: { dark_rmse_m: number | null };
  on: { dark_rmse_m: number | null };
  dark_improvement_pct: number | null;
  scans: number;
}

/** Upgrade 2: ADS-B-aided radar bias calibration. */
export function CalibrationCard() {
  const cal = useStore((s) => s.frame?.calibration ?? null);
  const showTruth = useStore((s) => s.layers.truth);
  const replaying = useStore((s) => s.frame?.mode === "replay");
  const [cmp, setCmp] = useState<Compare | null>(null);
  const [busy, setBusy] = useState(false);
  if (!cal) return null;

  const toggle = async () => {
    await fetch("/api/calibration", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ enabled: !cal.enabled }),
    }).catch(() => undefined);
  };
  const measure = async () => {
    setBusy(true);
    try {
      const r = await fetch("/api/calibration/compare?scans=45");
      if (r.ok) setCmp((await r.json()) as Compare);
    } finally {
      setBusy(false);
    }
  };

  const state = !cal.enabled ? "OFF" : cal.converged ? "CONVERGED" : cal.applied ? "APPLYING" : "COLLECTING";
  const stateCol = state === "CONVERGED" ? "text-phosphor" : state === "OFF" ? "text-slate-500" : "text-caution";
  const progress = Math.min(cal.pairs / cal.min_pairs, 1);

  return (
    <div className="rounded-md border border-ink-700 bg-ink-850 p-2.5" data-testid="calibration-card">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400">
          <Crosshair className="h-3.5 w-3.5" aria-hidden /> Radar calibration (from ADS-B)
        </div>
        <span className={`font-mono text-[10px] font-bold ${stateCol}`} data-testid="calibration-state">
          {state}
          {cal.converged_at_s !== null && state === "CONVERGED" ? ` @${cal.converged_at_s.toFixed(0)}s` : ""}
        </span>
      </div>
      <div className="mt-1.5 grid grid-cols-2 gap-2 font-mono">
        <div>
          <div className="text-[9px] uppercase tracking-wider text-slate-500">Range bias</div>
          <div className="text-[15px] text-slate-100" data-testid="cal-range">
            {cal.range_bias_m.toFixed(1)} m
            {cal.range_stderr_m !== null && <span className="text-[10px] text-slate-500"> ±{cal.range_stderr_m.toFixed(1)}</span>}
          </div>
          {showTruth && cal.injected && <div className="text-[10px] text-slate-400">truth {cal.injected.range_bias_m.toFixed(1)} m</div>}
        </div>
        <div>
          <div className="text-[9px] uppercase tracking-wider text-slate-500">Azimuth bias</div>
          <div className="text-[15px] text-slate-100" data-testid="cal-az">
            {cal.az_bias_deg.toFixed(2)}°
            {cal.az_stderr_deg !== null && <span className="text-[10px] text-slate-500"> ±{cal.az_stderr_deg.toFixed(2)}</span>}
          </div>
          {showTruth && cal.injected && <div className="text-[10px] text-slate-400">truth {cal.injected.az_bias_deg.toFixed(2)}°</div>}
        </div>
      </div>
      <div className="mt-1.5">
        <div className="h-1.5 overflow-hidden rounded bg-ink-700" title={`${cal.pairs} radar/ADS-B pairs (correction applies from ${cal.min_pairs})`}>
          <div className={`h-full ${cal.applied ? "bg-phosphor" : "bg-caution"}`} style={{ width: `${progress * 100}%` }} />
        </div>
        <div className="mt-0.5 flex justify-between font-mono text-[10px] text-slate-500">
          <span>{cal.pairs} pairs{cal.applied ? " · correction applied" : ` · applies at ${cal.min_pairs}`}</span>
          <span>{cal.rejected} rejected{cal.quarantined.length ? ` · ignoring ${cal.quarantined.join(", ")}` : ""}</span>
        </div>
      </div>
      {cmp && (
        <div className="mt-1.5 rounded border border-ink-700 bg-ink-900 px-2 py-1 font-mono text-[11px]" data-testid="cal-compare">
          Dark-target error ({cmp.scans} scans, same seed): off {cmp.off.dark_rmse_m?.toFixed(1) ?? "--"} m → on{" "}
          <span className="text-phosphor">{cmp.on.dark_rmse_m?.toFixed(1) ?? "--"} m</span>
          {cmp.dark_improvement_pct !== null && <span className="text-slate-400"> ({cmp.dark_improvement_pct.toFixed(0)}% lower)</span>}
        </div>
      )}
      {!replaying && (
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          <div className="w-24">
            <Toggle label="Correct" checked={cal.enabled} onChange={toggle} />
          </div>
          <button onClick={measure} disabled={busy} className="rounded border border-ink-600 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-ink-800 disabled:opacity-50">
            {busy ? "Measuring…" : "Measure before/after"}
          </button>
          <button
            onClick={() => void api.params({ adsb_spoof: true })}
            title="Make one aircraft's ADS-B drift away: the estimator must reject it"
            className="flex items-center gap-1 rounded border border-caution/50 px-2 py-0.5 text-[11px] text-caution hover:bg-caution/10"
          >
            <ShieldAlert className="h-3 w-3" aria-hidden /> Spoofed ADS-B test
          </button>
        </div>
      )}
    </div>
  );
}
