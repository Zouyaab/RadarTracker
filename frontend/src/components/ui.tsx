import type { ReactNode } from "react";
import type { TrackClass } from "../types";
import { CLASS_LABEL } from "../format";

export function Panel({ title, right, children, className = "" }: { title: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`flex min-h-0 flex-col rounded-lg border border-ink-700 bg-ink-900/90 ${className}`}>
      <header className="flex items-center justify-between border-b border-ink-700 px-3 py-1.5">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">{title}</h2>
        {right}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}

const CLASS_STYLE: Record<TrackClass, string> = {
  cooperative: "bg-coop/15 text-coop ring-coop/40",
  dark: "bg-dark/15 text-dark ring-dark/40",
  clutter_suspect: "bg-clutter/15 text-clutter ring-clutter/40",
  unknown: "bg-slate-400/10 text-slate-300 ring-slate-400/30",
};

const CLASS_SHAPE: Record<TrackClass, string> = { cooperative: "●", dark: "◆", clutter_suspect: "▲", unknown: "■" };

export function ClassBadge({ klass }: { klass: TrackClass }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ring-1 ${CLASS_STYLE[klass]}`}>
      <span aria-hidden>{CLASS_SHAPE[klass]}</span>
      {CLASS_LABEL[klass]}
    </span>
  );
}

export function Toggle({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: () => void; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 py-1 text-[12px] text-slate-300" title={hint}>
      <span>{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={onChange}
        className={`relative h-4 w-7 rounded-full transition-colors ${checked ? "bg-phosphor/70" : "bg-ink-600"}`}
      >
        <span className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition-all ${checked ? "left-3.5" : "left-0.5"}`} />
      </button>
    </label>
  );
}

export function Slider({
  label, value, min, max, step, unit, onChange, testId,
}: { label: string; value: number; min: number; max: number; step: number; unit: string; onChange: (v: number) => void; testId?: string }) {
  return (
    <label className="block py-1">
      <div className="flex items-baseline justify-between text-[12px] text-slate-300">
        <span>{label}</span>
        <span className="font-mono text-phosphor">
          {value.toFixed(step < 1 ? (step < 0.1 ? 2 : 1) : 0)}
          <span className="text-slate-500"> {unit}</span>
        </span>
      </div>
      <input
        data-testid={testId}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-1 w-full accent-[#3df58f]"
      />
    </label>
  );
}
