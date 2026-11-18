import { useEffect } from "react";
import { X } from "lucide-react";
import { useStore } from "../store";

export function Toast() {
  const toast = useStore((s) => s.toast);
  const show = useStore((s) => s.showToast);
  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => show(null), 5000);
    return () => window.clearTimeout(t);
  }, [toast, show]);
  if (!toast) return null;
  return (
    <div role="status" className="fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-md border border-warning/60 bg-ink-900 px-4 py-2 text-[12px] text-slate-200 shadow-xl">
      {toast}
      <button aria-label="Dismiss" onClick={() => show(null)} className="text-slate-400 hover:text-slate-100">
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

export function ConnectionOverlay() {
  const conn = useStore((s) => s.conn);
  const hasFrame = useStore((s) => s.frame !== null);
  const localReplay = useStore((s) => s.localReplay);
  if (conn === "live" || conn === "mock" || localReplay) return null;
  return (
    <div className="pointer-events-none absolute inset-x-0 top-3 z-10 flex justify-center">
      <div className="rounded-md border border-warning/60 bg-ink-900/95 px-4 py-2 text-[12px] text-slate-200 shadow-xl">
        {conn === "connecting" && !hasFrame ? "Connecting to the Orbitron server…" : "Connection lost. Reconnecting automatically… (showing the last frame)"}
        <div className="mt-0.5 text-[11px] text-slate-400">No server? Use “Load recording…” at the bottom to play a backup demo in the browser.</div>
      </div>
    </div>
  );
}
