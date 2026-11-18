import { useEffect, useState } from "react";
import { Download, X } from "lucide-react";

interface Row {
  id: string;
  kind: string;
  level: string;
  max_level: string;
  state: string;
  first_t: number;
  last_t: number;
  acked_t: number | null;
  message: string;
}

/** Upgrade 4: full alert history with workflow state, exportable as CSV. */
export function AlertLog({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  useEffect(() => {
    const load = () =>
      fetch("/api/alerts/log")
        .then((r) => (r.ok ? r.json() : []))
        .then((d) => setRows(d as Row[]))
        .catch(() => setRows([]));
    load();
    const t = window.setInterval(load, 2000);
    return () => window.clearInterval(t);
  }, []);
  return (
    <div className="absolute inset-x-6 bottom-6 top-12 z-20 flex flex-col rounded-lg border border-ink-600 bg-ink-900 shadow-2xl" data-testid="alert-log">
      <header className="flex items-center justify-between border-b border-ink-700 px-3 py-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-300">Alert log</h2>
        <div className="flex items-center gap-3">
          <a href="/api/alerts/log.csv" className="flex items-center gap-1 text-[11px] text-phosphor hover:underline" data-testid="alert-log-csv">
            <Download className="h-3.5 w-3.5" aria-hidden /> Export CSV
          </a>
          <button aria-label="Close alert log" onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full font-mono text-[11px]">
          <thead className="sticky top-0 bg-ink-900 text-[10px] uppercase text-slate-500">
            <tr>
              <th className="px-2 py-1 text-left">Start</th>
              <th className="px-2 py-1 text-left">End</th>
              <th className="px-2 py-1 text-left">State</th>
              <th className="px-2 py-1 text-left">Max level</th>
              <th className="px-2 py-1 text-left">Message</th>
            </tr>
          </thead>
          <tbody>
            {(rows ?? []).map((r) => (
              <tr key={`${r.id}-${r.first_t}`} className="border-t border-ink-800 text-slate-300">
                <td className="px-2 py-1">{r.first_t.toFixed(0)} s</td>
                <td className="px-2 py-1">{r.state === "CLEARED" ? `${r.last_t.toFixed(0)} s` : "active"}</td>
                <td className="px-2 py-1">{r.state}</td>
                <td className={`px-2 py-1 ${r.max_level === "warning" ? "text-warning" : r.max_level === "caution" ? "text-caution" : "text-advisory"}`}>{r.max_level}</td>
                <td className="px-2 py-1 font-sans">{r.message}</td>
              </tr>
            ))}
            {rows && rows.length === 0 && (
              <tr><td colSpan={5} className="px-2 py-4 text-center font-sans text-slate-500">No alerts yet in this run.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
