import { useStore } from "../store";
import type { Track } from "../types";
import { ClassBadge, Panel } from "./ui";

const ORDER: Record<Track["klass"], number> = { dark: 0, unknown: 1, cooperative: 2, clutter_suspect: 3 };

const NO_TRACKS: Track[] = [];

export function TrackTable() {
  const tracks = useStore((s) => s.frame?.tracks ?? NO_TRACKS);
  const selectedId = useStore((s) => s.selectedId);
  const select = useStore((s) => s.select);
  const setExplain = useStore((s) => s.setExplain);
  const confirmed = tracks
    .filter((t) => t.status !== "tentative")
    .sort((a, b) => ORDER[a.klass] - ORDER[b.klass] || a.id - b.id);
  const tentative = tracks.length - confirmed.length;

  return (
    <Panel title="Tracks" right={<span className="font-mono text-[10px] text-slate-500">{confirmed.length} confirmed · {tentative} tentative</span>}>
      <div className="h-full overflow-y-auto">
        <table className="w-full text-[12px]" data-testid="track-table">
          <thead className="sticky top-0 bg-ink-900 text-[10px] uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-2 py-1 text-left font-medium">ID</th>
              <th className="px-1 py-1 text-left font-medium">Class</th>
              <th className="px-1 py-1 text-right font-medium">m/s</th>
              <th className="px-1 py-1 text-right font-medium">Hdg</th>
              <th className="px-1 py-1 text-right font-medium">Age</th>
              <th className="px-2 py-1 text-left font-medium">ICAO</th>
              <th className="px-1 py-1" aria-label="Explain" />
            </tr>
          </thead>
          <tbody className="font-mono">
            {confirmed.map((t) => (
              <tr
                key={t.id}
                onClick={() => select(t.id === selectedId ? null : t.id)}
                className={`cursor-pointer border-t border-ink-800 hover:bg-ink-800 ${t.id === selectedId ? "bg-ink-700/70" : ""} ${
                  t.status === "coasting" ? "text-slate-400" : "text-slate-200"
                }`}
              >
                <td className="px-2 py-1">
                  T{t.id}
                  {t.status === "coasting" && <span className="ml-1 text-[9px] text-slate-500">CST</span>}
                </td>
                <td className="px-1 py-1"><ClassBadge klass={t.klass} /></td>
                <td className="px-1 py-1 text-right">{t.speed.toFixed(0)}</td>
                <td className="px-1 py-1 text-right">{String(Math.round(t.heading)).padStart(3, "0")}</td>
                <td className="px-1 py-1 text-right">{t.age.toFixed(0)}s</td>
                <td className="truncate px-2 py-1 text-coop">
                  {t.icao ?? <span className="text-slate-600">--</span>}
                  {t.flags.adsb_mismatch && <span className="ml-1 text-caution">!</span>}
                </td>
                <td className="px-1 py-1 text-right">
                  {t.explain && (
                    <button
                      data-testid={`why-track-${t.id}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setExplain({ kind: "track", id: t.id });
                      }}
                      className="rounded border border-advisory/50 px-1 font-sans text-[10px] text-advisory hover:bg-advisory/15"
                    >
                      Why?
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {confirmed.length === 0 && (
              <tr>
                <td colSpan={7} className="px-2 py-4 text-center font-sans text-slate-500">Waiting for tracks to confirm (3 hits in 5 scans)…</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
