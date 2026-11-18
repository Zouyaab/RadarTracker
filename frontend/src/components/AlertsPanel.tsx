import { useEffect, useRef, useState } from "react";
import { AlertTriangle, EyeOff, Gauge, MapPinned, Navigation, RotateCcw, ServerCrash, ShieldAlert, Siren } from "lucide-react";
import { useStore } from "../store";
import { alertSound } from "../audio";
import type { Alert } from "../types";
import { Panel } from "./ui";

const LEVEL_STYLE: Record<Alert["level"], string> = {
  warning: "border-warning/70 bg-warning/10 text-warning",
  caution: "border-caution/60 bg-caution/10 text-caution",
  advisory: "border-advisory/50 bg-advisory/10 text-advisory",
};

function Icon({ a }: { a: Alert }) {
  const cls = "h-4 w-4 shrink-0";
  if (a.kind === "zone") return <MapPinned className={cls} aria-hidden />;
  if (a.kind === "adsb_mismatch") return <ShieldAlert className={cls} aria-hidden />;
  if (a.kind === "track_lost") return <EyeOff className={cls} aria-hidden />;
  if (a.kind === "track_recovered") return <RotateCcw className={cls} aria-hidden />;
  if (a.kind === "manoeuvre") return <Navigation className={cls} aria-hidden />;
  if (a.kind === "low_confidence") return <Gauge className={cls} aria-hidden />;
  if (a.kind === "system") return <ServerCrash className={cls} aria-hidden />;
  return a.level === "warning" ? <Siren className={cls} aria-hidden /> : <AlertTriangle className={cls} aria-hidden />;
}

const NO_ALERTS: Alert[] = [];

export function AlertsPanel() {
  const alerts = useStore((s) => s.frame?.alerts ?? NO_ALERTS);
  const focusOn = useStore((s) => s.focusOn);
  const setExplain = useStore((s) => s.setExplain);
  const replaying = useStore((s) => s.frame?.mode === "replay");
  const seen = useRef(new Set<string>());
  const [flash, setFlash] = useState<Set<string>>(new Set());

  useEffect(() => {
    const fresh = alerts.filter((a) => a.level === "warning" && a.state !== "ACKNOWLEDGED" && !seen.current.has(`${a.id}:warning`));
    // Upgrade 4: beep once per new (id, level) that is not acknowledged; warning beats caution.
    const beep = alerts.filter((a) => a.level !== "advisory" && a.state !== "ACKNOWLEDGED" && !seen.current.has(`${a.id}:${a.level}`));
    if (beep.length) alertSound.play(beep.some((a) => a.level === "warning") ? "warning" : "caution");
    for (const a of alerts) seen.current.add(`${a.id}:${a.level}`);
    if (fresh.length) {
      setFlash(new Set(fresh.map((a) => a.id)));
      const t = window.setTimeout(() => setFlash(new Set()), 2800);
      return () => window.clearTimeout(t);
    }
  }, [alerts]);

  const counts = { warning: 0, caution: 0, advisory: 0 };
  for (const a of alerts) counts[a.level] += 1;

  return (
    <Panel
      title="Alerts"
      right={
        <div className="flex gap-1.5 font-mono text-[10px]">
          <span className="text-warning">{counts.warning} WRN</span>
          <span className="text-caution">{counts.caution} CAU</span>
          <span className="text-advisory">{counts.advisory} ADV</span>
        </div>
      }
    >
      <ul className="max-h-full space-y-1.5 overflow-y-auto p-2" data-testid="alerts-list" aria-live="polite">
        {alerts.length === 0 && (
          <li className="px-1 py-3 text-center text-[12px] text-slate-500">No active alerts. Separation is being monitored for every confirmed track.</li>
        )}
        {alerts.map((a) => (
          <li key={a.id}>
            <button
              onClick={() => focusOn(a.x, a.y, [a.a, a.b].filter((v): v is number => v !== null))}
              className={`flex w-full items-start gap-2 rounded-md border px-2 py-1.5 text-left transition-colors hover:brightness-125 ${LEVEL_STYLE[a.level]} ${
                flash.has(a.id) && a.state !== "ACKNOWLEDGED" ? "animate-flash" : ""
              } ${a.state === "ACKNOWLEDGED" ? "opacity-70" : ""}`}
            >
              <Icon a={a} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between font-mono text-[10px] font-bold uppercase tracking-wider">
                  <span>
                    {a.level} · {a.kind === "adsb_mismatch" ? "ADS-B" : a.kind.replace("_", " ")}
                  </span>
                  <span className="flex items-center gap-2">
                    {a.tcpa_s !== null && <span>{Math.round(a.tcpa_s)} s</span>}
                    {a.state && <span className="text-[9px] opacity-80" data-testid={`alert-state-${a.id}`}>{a.state === "ACKNOWLEDGED" ? "ACK'D" : a.state}</span>}
                    {a.state === "NEW" && !replaying && (
                      <span
                        role="button"
                        tabIndex={0}
                        data-testid={`ack-${a.id}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          void fetch(`/api/alerts/${encodeURIComponent(a.id)}/ack`, { method: "POST" });
                        }}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.stopPropagation();
                            void fetch(`/api/alerts/${encodeURIComponent(a.id)}/ack`, { method: "POST" });
                          }
                        }}
                        className="rounded bg-current/20 px-1 normal-case tracking-normal ring-1 ring-current hover:bg-white/10"
                      >
                        ACK
                      </span>
                    )}
                    {a.explain && (
                      <span
                        role="button"
                        tabIndex={0}
                        data-testid={`why-alert-${a.id}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          setExplain({ kind: "alert", id: a.id });
                        }}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.stopPropagation();
                            setExplain({ kind: "alert", id: a.id });
                          }
                        }}
                        className="rounded border border-current px-1 normal-case tracking-normal hover:bg-white/10"
                      >
                        Why?
                      </span>
                    )}
                  </span>
                </div>
                <div className="text-[12px] leading-snug text-slate-200">{a.message}</div>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
