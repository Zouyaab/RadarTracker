import { useStore } from "../store";

export function Legend() {
  const scenario = useStore((s) => s.scenarios.find((x) => x.name === s.frame?.scenario));
  const items = [
    { sym: "●", col: "text-coop", label: "Cooperative (ADS-B)" },
    { sym: "◆", col: "text-dark", label: "DARK (radar only)" },
    { sym: "■", col: "text-slate-300", label: "Unknown" },
    { sym: "▲", col: "text-clutter", label: "Clutter suspect" },
    { sym: "·", col: "text-slate-400", label: "Raw plot" },
    { sym: "✕", col: "text-warning", label: "Closest approach" },
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-[11px] text-slate-400">
      {scenario && (
        <span className="mr-2 truncate text-slate-300" title={scenario.description}>
          <span className="font-semibold text-slate-100">{scenario.title}:</span> {scenario.description}
        </span>
      )}
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1">
          <span className={`${i.col} text-[13px] leading-none`} aria-hidden>{i.sym}</span>
          {i.label}
        </span>
      ))}
    </div>
  );
}
