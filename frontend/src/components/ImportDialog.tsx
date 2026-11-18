import { useState } from "react";
import { FileUp, X } from "lucide-react";

/** Upgrade 5: import recorded plots / ADS-B CSV (drag and drop, preview, validation). */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const [plots, setPlots] = useState<{ name: string; text: string } | null>(null);
  const [adsb, setAdsb] = useState<{ name: string; text: string } | null>(null);
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const read = async (file: File) => ({ name: file.name, text: await file.text() });
  const onDrop = async (e: React.DragEvent, which: "plots" | "adsb") => {
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) (which === "plots" ? setPlots : setAdsb)(await read(f));
  };
  const preview = (text: string) => text.split(/\r?\n/).filter(Boolean).slice(0, 6);

  const submit = async () => {
    if (!plots) {
      setMsg({ ok: false, text: "Add a plots CSV first." });
      return;
    }
    setBusy(true);
    try {
      const body = {
        plots_csv: plots.text,
        adsb_csv: adsb?.text ?? null,
        radar_lat: lat ? Number(lat) : null,
        radar_lon: lon ? Number(lon) : null,
      };
      const r = await fetch("/api/import", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json().catch(() => ({}));
      if (r.ok) {
        setMsg({ ok: true, text: `Imported ${d.scans} scans and ${d.adsb_reports} ADS-B reports. Now playing as IMPORTED DATA.` });
        window.setTimeout(onClose, 1200);
      } else {
        const detail = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail);
        setMsg({ ok: false, text: detail || `Import failed (${r.status})` });
      }
    } finally {
      setBusy(false);
    }
  };

  const Drop = ({ which, file, label }: { which: "plots" | "adsb"; file: { name: string; text: string } | null; label: string }) => (
    <label
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => void onDrop(e, which)}
      className="block cursor-pointer rounded-md border border-dashed border-ink-600 p-2 hover:border-phosphor/60"
      data-testid={`drop-${which}`}
    >
      <div className="flex items-center gap-2 text-[12px] text-slate-300">
        <FileUp className="h-4 w-4 text-phosphor" aria-hidden /> {file ? file.name : label}
      </div>
      <input
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        onChange={async (e) => {
          const f = e.target.files?.[0];
          if (f) (which === "plots" ? setPlots : setAdsb)(await read(f));
        }}
      />
      {file && (
        <pre className="mt-1 max-h-24 overflow-auto rounded bg-ink-950 p-1 font-mono text-[10px] text-slate-400" data-testid={`preview-${which}`}>
          {preview(file.text).join("\n")}
        </pre>
      )}
    </label>
  );

  return (
    <div className="absolute inset-0 z-40 flex items-start justify-center bg-black/50 pt-16" data-testid="import-dialog">
      <div className="w-[520px] rounded-lg border border-ink-600 bg-ink-900 shadow-2xl">
        <header className="flex items-center justify-between border-b border-ink-700 px-3 py-2">
          <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-300">Import recorded data</h2>
          <button aria-label="Close import" onClick={onClose} className="text-slate-400 hover:text-white"><X className="h-4 w-4" /></button>
        </header>
        <div className="space-y-2.5 p-3">
          <p className="text-[11px] text-slate-400">Plots: <code>t,range_m,az_deg</code> or <code>t,x,y</code>. ADS-B (optional): <code>t,icao,lat,lon[,vx,vy]</code> or <code>t,icao,x,y[,vx,vy]</code>. See docs/IMPORT.md.</p>
          <Drop which="plots" file={plots} label="Drop the plots CSV here or click to choose" />
          <Drop which="adsb" file={adsb} label="Drop the ADS-B CSV here (optional)" />
          <div className="flex gap-2">
            <input aria-label="Radar latitude" placeholder="Radar latitude (for lat/lon ADS-B)" value={lat} onChange={(e) => setLat(e.target.value)} className="flex-1 rounded border border-ink-600 bg-ink-850 px-2 py-1 font-mono text-[11px] text-slate-200" />
            <input aria-label="Radar longitude" placeholder="Radar longitude" value={lon} onChange={(e) => setLon(e.target.value)} className="flex-1 rounded border border-ink-600 bg-ink-850 px-2 py-1 font-mono text-[11px] text-slate-200" />
          </div>
          {msg && <div className={`rounded px-2 py-1 text-[12px] ${msg.ok ? "bg-phosphor/10 text-phosphor" : "bg-warning/10 text-warning"}`} data-testid="import-msg">{msg.text}</div>}
          <div className="flex items-center justify-between">
            <span className="text-[10px] text-slate-500">Exports: <a className="text-phosphor hover:underline" href="/api/export/tracks.csv">tracks.csv</a> · <a className="text-phosphor hover:underline" href="/api/export/tracks.geojson">tracks.geojson</a> · <a className="text-phosphor hover:underline" href="/api/export/alerts.csv">alerts.csv</a></span>
            <button onClick={submit} disabled={busy} className="rounded-md border border-phosphor/50 bg-phosphor/15 px-3 py-1 text-[12px] font-semibold text-phosphor hover:bg-phosphor/25 disabled:opacity-50">
              {busy ? "Importing…" : "Import and run"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
