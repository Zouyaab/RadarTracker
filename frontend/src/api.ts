import { useStore } from "./store";
import type { ParamsUpdate, ScenarioInfo } from "./types";
import { MOCK, mockControl } from "./net/stream";

async function call<T>(path: string, body?: unknown): Promise<T | null> {
  if (MOCK) return mockControl(path, body) as T;
  try {
    const res = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      useStore.getState().showToast(`Request failed (${res.status}): ${JSON.stringify(detail.detail ?? detail)}`);
      return null;
    }
    return (await res.json()) as T;
  } catch {
    useStore.getState().showToast("Can't reach the Orbitron server. Is the backend running?");
    return null;
  }
}

export const api = {
  scenarios: () => call<ScenarioInfo[]>("/api/scenarios"),
  control: (action: "play" | "pause" | "reset" | "step" | null, speed?: number) =>
    call("/api/control", { ...(action ? { action } : {}), ...(speed !== undefined ? { speed } : {}) }),
  scenario: (name: string, seed?: number, params?: ParamsUpdate) => call("/api/scenario", { name, seed, params }),
  params: (p: ParamsUpdate) => call("/api/params", p),
  benchmark: () => call<unknown>("/api/benchmark"),
};
