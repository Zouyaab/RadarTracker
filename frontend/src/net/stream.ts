import { useStore } from "../store";
import type { Frame } from "../types";
import { MockStream } from "../mock/mockStream";

/** Set VITE_MOCK=1 to run the UI without the backend (offline UI development and tests). */
export const MOCK = import.meta.env.VITE_MOCK === "1";

let mock: MockStream | null = null;

export function mockControl(path: string, body: unknown): unknown {
  return mock?.control(path, body) ?? null;
}

/** Connect to /ws/stream with exponential back-off reconnect. Returns a stop function. */
export function startStream(): () => void {
  const { ingest, setConn } = useStore.getState();
  if (MOCK) {
    mock = new MockStream(ingest);
    setConn("mock");
    mock.start();
    return () => mock?.stop();
  }

  let ws: WebSocket | null = null;
  let stopped = false;
  let retry = 0;
  let timer: number | undefined;
  let ping: number | undefined;

  const connect = () => {
    if (stopped) return;
    setConn("connecting");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws/stream`);
    ws.onopen = () => {
      retry = 0;
      setConn("live");
      ping = window.setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 15000);
    };
    ws.onmessage = (ev) => {
      if (useStore.getState().localReplay) return; // a local recording owns the screen
      try {
        ingest(JSON.parse(ev.data as string) as Frame);
      } catch {
        // A malformed frame is skipped; the next scan replaces it.
      }
    };
    ws.onclose = () => {
      window.clearInterval(ping);
      if (stopped) return;
      setConn("offline");
      const delay = Math.min(500 * 2 ** retry, 5000);
      retry += 1;
      timer = window.setTimeout(connect, delay);
    };
    ws.onerror = () => ws?.close();
  };

  connect();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    window.clearInterval(ping);
    ws?.close();
  };
}
