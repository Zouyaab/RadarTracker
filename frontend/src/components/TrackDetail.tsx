import { useStore } from "../store";
import { ClassBadge, Panel } from "./ui";

export function TrackDetail() {
  const track = useStore((s) => s.frame?.tracks.find((t) => t.id === s.selectedId) ?? null);
  const focusOn = useStore((s) => s.focusOn);

  if (!track) {
    return (
      <Panel title="Selected track">
        <p className="p-3 text-[12px] text-slate-500">Click a track on the scope or in the table to see its filter state.</p>
      </Panel>
    );
  }
  const sx = Math.sqrt(track.pos_cov[0][0]);
  const sy = Math.sqrt(track.pos_cov[1][1]);
  const modes = [
    { label: "Straight (CV)", v: track.mode_probs.cv, col: "bg-coop" },
    { label: "Turning (CT)", v: track.mode_probs.ct, col: "bg-phosphor" },
    { label: "Manoeuvre", v: track.mode_probs.mnv, col: "bg-caution" },
  ];

  return (
    <Panel
      title={`Track T${track.id}`}
      right={
        <button className="text-[10px] uppercase tracking-wider text-phosphor hover:underline" onClick={() => focusOn(track.x, track.y, [track.id])}>
          Centre
        </button>
      }
    >
      <div className="space-y-2 p-2.5 text-[12px]" data-testid="track-detail">
        <div className="flex items-center gap-2">
          <ClassBadge klass={track.klass} />
          <span className="font-mono text-slate-300">{track.icao ?? "no ADS-B"}</span>
          <span className="ml-auto font-mono text-[10px] uppercase text-slate-500">{track.status}</span>
        </div>
        <dl className="grid grid-cols-3 gap-x-2 gap-y-1 font-mono">
          <Item k="Speed" v={`${track.speed.toFixed(1)} m/s`} />
          <Item k="Heading" v={`${track.heading.toFixed(0)}°`} />
          <Item k="Turn" v={track.turn_rate_dps ? `${Math.abs(track.turn_rate_dps).toFixed(1)}°/s ${track.turn_rate_dps > 0 ? "L" : "R"}` : "--"} />
          <Item k="σ pos" v={`${Math.hypot(sx, sy).toFixed(0)} m`} />
          <Item k="Range" v={`${(Math.hypot(track.x, track.y) / 1000).toFixed(2)} km`} />
          <Item k="Age" v={`${track.age.toFixed(0)} s`} />
        </dl>
        <div>
          <div className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">IMM motion model probability</div>
          {modes.map((m) => (
            <div key={m.label} className="mb-1 flex items-center gap-2">
              <span className="w-24 shrink-0 text-[11px] text-slate-400">{m.label}</span>
              <div className="h-2 flex-1 overflow-hidden rounded bg-ink-700">
                <div className={`h-full ${m.col} transition-all duration-300`} style={{ width: `${(m.v * 100).toFixed(1)}%` }} />
              </div>
              <span className="w-9 text-right font-mono text-[11px] text-slate-300">{(m.v * 100).toFixed(0)}%</span>
            </div>
          ))}
        </div>
        {(track.flags.adsb_mismatch || track.flags.restricted_zone) && (
          <div className="rounded border border-caution/50 bg-caution/10 px-2 py-1 text-[11px] text-caution">
            {track.flags.adsb_mismatch && "ADS-B position disagrees with radar. "}
            {track.flags.restricted_zone && "Inside a restricted zone."}
          </div>
        )}
      </div>
    </Panel>
  );
}

function Item({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <dt className="text-[9px] uppercase tracking-wider text-slate-500">{k}</dt>
      <dd className="text-slate-200">{v}</dd>
    </div>
  );
}
