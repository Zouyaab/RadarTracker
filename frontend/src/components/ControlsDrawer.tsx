import { useEffect, useRef, useState } from "react";
import { Dices, Flame, RotateCcw, X } from "lucide-react";
import { api } from "../api";
import { useStore } from "../store";
import type { ParamsUpdate } from "../types";
import { Slider, Toggle } from "./ui";

const DEFAULTS: Required<ParamsUpdate> = {
  range_sigma: 30, az_sigma_deg: 0.5, pd: 0.9, clutter_rate: 6, adsb_enabled: true, adsb_spoof: false, adsb_dropout: 0,
  range_bias: 0, az_bias_deg: 0,
};
// Hard but survivable; judges can push the sliders further themselves.
const BREAK_IT: ParamsUpdate = { range_sigma: 90, az_sigma_deg: 1.5, pd: 0.7, clutter_rate: 30, adsb_dropout: 0.4 };

export function ControlsDrawer() {
  const open = useStore((s) => s.drawerOpen);
  const setDrawer = useStore((s) => s.setDrawer);
  const params = useStore((s) => s.frame?.params);
  const scenario = useStore((s) => s.frame?.scenario);
  const layers = useStore((s) => s.layers);
  const toggleLayer = useStore((s) => s.toggleLayer);
  const features = useStore((s) => s.features);
  const [local, setLocal] = useState<Required<ParamsUpdate>>(DEFAULTS);
  const editing = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const [seed, setSeed] = useState("");
  const [runwayHdg, setRunwayHdg] = useState(90);
  const [assoc, setAssoc] = useState<"gnn" | "jpda">("gnn");

  // Follow the server's values unless the user is mid-drag.
  useEffect(() => {
    if (!params || Date.now() - editing.current < 800) return;
    setLocal({
      range_sigma: params.range_sigma, az_sigma_deg: params.az_sigma_deg, pd: params.pd, clutter_rate: params.clutter_rate,
      adsb_enabled: params.adsb_enabled, adsb_spoof: params.adsb_spoof, adsb_dropout: params.adsb_dropout,
      range_bias: params.range_bias ?? 0, az_bias_deg: params.az_bias_deg ?? 0,
    });
  }, [params]);

  const push = (patch: ParamsUpdate, immediate = false) => {
    editing.current = Date.now();
    setLocal((l) => ({ ...l, ...patch }));
    window.clearTimeout(timer.current);
    if (immediate) void api.params(patch);
    else timer.current = window.setTimeout(() => void api.params(patch), 140);
  };

  if (!open) return null;
  return (
    <aside
      className="absolute right-3 top-3 z-20 flex max-h-[calc(100%-24px)] w-[300px] flex-col rounded-lg border border-ink-600 bg-ink-900 shadow-2xl shadow-black/60 backdrop-blur"
      aria-label="Controls"
      data-testid="controls-drawer"
    >
      <header className="flex items-center justify-between border-b border-ink-700 px-3 py-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-300">Sensor and scenario controls</h2>
        <button aria-label="Close controls" onClick={() => setDrawer(false)} className="text-slate-400 hover:text-slate-100">
          <X className="h-4 w-4" />
        </button>
      </header>
      <div className="space-y-3 overflow-y-auto p-3">
        <section>
          <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Primary radar</h3>
          <Slider testId="slider-range-sigma" label="Range noise σ" value={local.range_sigma} min={5} max={200} step={5} unit="m" onChange={(v) => push({ range_sigma: v })} />
          <Slider label="Azimuth noise σ" value={local.az_sigma_deg} min={0.1} max={3} step={0.1} unit="°" onChange={(v) => push({ az_sigma_deg: v })} />
          <Slider testId="slider-pd" label="Detection probability Pd" value={local.pd} min={0.3} max={1} step={0.05} unit="" onChange={(v) => push({ pd: v })} />
          <Slider testId="slider-clutter" label="Clutter per scan" value={local.clutter_rate} min={0} max={60} step={1} unit="" onChange={(v) => push({ clutter_rate: v })} />
        </section>
        {features.calibration && (
          <section>
            <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Radar misalignment (injected, simulated)</h3>
            <Slider testId="slider-range-bias" label="Range bias" value={local.range_bias} min={-150} max={150} step={5} unit="m" onChange={(v) => push({ range_bias: v })} />
            <Slider testId="slider-az-bias" label="Azimuth bias" value={local.az_bias_deg} min={-3} max={3} step={0.1} unit="°" onChange={(v) => push({ az_bias_deg: v })} />
            <button
              onClick={() => push({ range_bias: 60, az_bias_deg: 1.0 }, true)}
              className="mt-1 w-full rounded-md border border-ink-600 px-2 py-1 text-[11px] text-slate-300 hover:bg-ink-800"
            >
              Inject test bias (60 m, 1.0°)
            </button>
          </section>
        )}
        {features.jpda && (
          <section>
            <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Data association</h3>
            <div className="flex rounded-md border border-ink-700 p-0.5 text-[11px]" role="group" aria-label="Association method">
              {(["gnn", "jpda"] as const).map((a) => (
                <button
                  key={a}
                  data-testid={`assoc-${a}`}
                  onClick={() => {
                    setAssoc(a);
                    void fetch("/api/tracker", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ association: a }) });
                  }}
                  className={`flex-1 rounded px-2 py-1 ${assoc === a ? "bg-phosphor/20 text-phosphor" : "text-slate-400 hover:text-slate-200"}`}
                >
                  {a === "gnn" ? "GNN (Hungarian)" : "JPDA (soft)"}
                </button>
              ))}
            </div>
          </section>
        )}
        {features.corridors && (
          <section>
            <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Runway (approach corridors)</h3>
            <Slider testId="slider-runway-heading" label="Runway heading" value={runwayHdg} min={0} max={350} step={10} unit="°" onChange={(v) => {
              setRunwayHdg(v);
              void fetch("/api/runway", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ heading_deg: v }) });
            }} />
          </section>
        )}
        <section>
          <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">ADS-B</h3>
          <Toggle label="ADS-B feed on" checked={local.adsb_enabled} onChange={() => push({ adsb_enabled: !local.adsb_enabled }, true)} />
          <Toggle label="Spoof one aircraft" checked={local.adsb_spoof} onChange={() => push({ adsb_spoof: !local.adsb_spoof }, true)} hint="Only scenarios with a spoof target (ADS-B spoofing) react to this" />
          <Slider label="Message dropout" value={local.adsb_dropout} min={0} max={0.9} step={0.05} unit="" onChange={(v) => push({ adsb_dropout: v })} />
        </section>
        <section>
          <h3 className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Display layers</h3>
          <Toggle label="Raw radar plots" checked={layers.raw} onChange={() => toggleLayer("raw")} />
          <Toggle label="Ground truth (T)" checked={layers.truth} onChange={() => toggleLayer("truth")} hint="White crosses at true positions; clutter plots turn amber" />
          <Toggle label="2σ uncertainty ellipses (E)" checked={layers.ellipses} onChange={() => toggleLayer("ellipses")} />
          <Toggle label="Predicted path, 60 s" checked={layers.predicted} onChange={() => toggleLayer("predicted")} />
          <Toggle label="Track trails" checked={layers.trails} onChange={() => toggleLayer("trails")} />
          <Toggle label="ADS-B reports" checked={layers.adsb} onChange={() => toggleLayer("adsb")} />
        </section>
        <section className="space-y-2">
          <button
            data-testid="break-it"
            onClick={() => push(BREAK_IT, true)}
            className="flex w-full items-center justify-center gap-2 rounded-md border border-warning/60 bg-warning/15 px-3 py-2 text-[12px] font-semibold text-warning hover:bg-warning/25"
          >
            <Flame className="h-4 w-4" aria-hidden /> Try to break it
          </button>
          <button
            onClick={() => push(DEFAULTS, true)}
            className="flex w-full items-center justify-center gap-2 rounded-md border border-ink-600 px-3 py-1.5 text-[12px] text-slate-300 hover:bg-ink-800"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Default sensor settings
          </button>
          <div className="flex gap-2">
            <input
              aria-label="Seed"
              value={seed}
              onChange={(e) => setSeed(e.target.value.replace(/\D/g, ""))}
              placeholder="Seed"
              className="w-24 rounded-md border border-ink-600 bg-ink-850 px-2 py-1 font-mono text-[12px] text-slate-200 focus:outline-none focus:ring-1 focus:ring-phosphor/60"
            />
            <button
              onClick={() => scenario && api.scenario(scenario, seed ? Number(seed) : Math.floor(Math.random() * 100000), local)}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-md border border-ink-600 px-2 py-1 text-[12px] text-slate-300 hover:bg-ink-800"
            >
              <Dices className="h-3.5 w-3.5" aria-hidden /> {seed ? "Run seed" : "New random seed"}
            </button>
          </div>
        </section>
      </div>
    </aside>
  );
}
