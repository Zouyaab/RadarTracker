// Shape of backend/benchmark_results.json (see backend/orbitron/benchmark.py).

export interface Stat {
  mean: number | null;
  ci: number | null;
  n: number;
}

export interface BenchmarkResults {
  generated: string;
  git_commit: string | null;
  seeds: number[];
  scans_per_run: number;
  scan_period_s: number;
  scenarios: string[];
  methods: { id: string; label: string; description: string }[];
  metrics: { id: string; label: string; unit: string; better: "lower" | "higher" }[];
  results: Record<string, Record<string, Record<string, Stat>>>;
  headline: string;
  runtime_s: number;
  workers: number;
}

export const METHOD_COLORS: Record<string, string> = {
  raw: "#8b9ab3",
  nn_ab: "#ffb020",
  ours_cv: "#2fd4ff",
  ours_full: "#3df58f",
};

const SHORT: Record<string, string> = {
  normal: "normal",
  crossing: "crossing",
  heavy_clutter: "clutter",
  dark_glider_conflict: "dark glider",
  stress: "stress",
};

export function shortName(s: string): string {
  return SHORT[s] ?? s.replace(/_/g, " ");
}

/** Rows for a grouped bar chart: one row per scenario, one key per method. */
export function chartRows(r: BenchmarkResults, metric: string, methods: string[]): Record<string, string | number | null>[] {
  return r.scenarios.map((s) => {
    const row: Record<string, string | number | null> = { scenario: shortName(s), key: s };
    for (const m of methods) row[m] = r.results[s]?.[m]?.[metric]?.mean ?? null;
    return row;
  });
}

/** Best method for a metric in a scenario (ties broken by order), used to highlight table cells. */
export function bestMethod(r: BenchmarkResults, scenario: string, metric: string, better: "lower" | "higher"): string | null {
  let best: string | null = null;
  let bestV = better === "lower" ? Infinity : -Infinity;
  for (const m of r.methods) {
    const v = r.results[scenario]?.[m.id]?.[metric]?.mean;
    if (v === null || v === undefined) continue;
    if (better === "lower" ? v < bestV : v > bestV) {
      bestV = v;
      best = m.id;
    }
  }
  return best;
}
