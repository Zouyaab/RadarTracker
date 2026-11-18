// One replay controller for both sources: the server (same WebSocket) or a local in-browser player
// that needs no backend at all (backup demo).
import { useStore } from "../store";
import type { Frame } from "../types";
import { computeTicks, fetchRecording, type Tick } from "./recording";

class LocalPlayer {
  frames: Frame[] = [];
  name = "";
  index = 0;
  playing = false;
  speed = 1;
  private timer: number | undefined;

  load(name: string, frames: Frame[]) {
    this.stop();
    this.name = name;
    this.frames = frames;
    this.index = 0;
    this.emit();
  }

  emit() {
    const f = this.frames[this.index];
    if (!f) return;
    useStore.getState().ingest({
      ...f,
      mode: "replay",
      running: this.playing,
      speed: this.speed,
      replay: { name: this.name, index: this.index, total: this.frames.length, playing: this.playing, speed: this.speed },
    });
  }

  private schedule() {
    window.clearTimeout(this.timer);
    if (!this.playing) return;
    const period = ((this.frames[this.index]?.params.scan_period ?? 2) * 1000) / this.speed;
    this.timer = window.setTimeout(() => {
      if (this.index >= this.frames.length - 1) {
        this.playing = false;
      } else {
        this.index += 1;
      }
      this.emit();
      this.schedule();
    }, period);
  }

  play() {
    if (this.index >= this.frames.length - 1) this.index = 0;
    this.playing = true;
    this.emit();
    this.schedule();
  }

  pause() {
    this.playing = false;
    this.schedule();
    this.emit();
  }

  seek(i: number) {
    this.index = Math.max(0, Math.min(i, this.frames.length - 1));
    this.emit();
  }

  setSpeed(s: number) {
    this.speed = s;
    this.emit();
    this.schedule();
  }

  stop() {
    this.playing = false;
    window.clearTimeout(this.timer);
  }
}

export const localPlayer = new LocalPlayer();

async function post(path: string, body: unknown): Promise<Record<string, unknown> | null> {
  try {
    const res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      useStore.getState().showToast(`${path}: ${data.detail ?? res.status}`);
      return null;
    }
    return data;
  } catch {
    useStore.getState().showToast("Can't reach the Orbitron server.");
    return null;
  }
}

function setTicks(ticks: Tick[], source: "server" | "local", name: string) {
  useStore.getState().setReplayMeta({ ticks, source, name });
}

export const replay = {
  /** Load a recording on the server (shared by every connected screen). */
  async loadServer(name: string) {
    localPlayer.stop();
    useStore.getState().setLocalReplay(false);
    const st = await post("/api/replay", { action: "load", name });
    if (!st) return;
    try {
      const tl = await (await fetch("/api/replay/timeline")).json();
      setTicks(tl.ticks as Tick[], "server", name);
    } catch {
      setTicks([], "server", name);
    }
  },
  /** Load a static recording file in the browser; works with the backend stopped. */
  async loadLocal(name: string, url: string) {
    try {
      const { frames } = await fetchRecording(url);
      useStore.getState().setLocalReplay(true);
      setTicks(computeTicks(frames), "local", name);
      localPlayer.load(name, frames);
    } catch (e) {
      useStore.getState().showToast(`Could not play ${name}: ${(e as Error).message}`);
    }
  },
  isLocal: () => useStore.getState().localReplay,
  play() {
    if (this.isLocal()) localPlayer.play();
    else void post("/api/replay", { action: "play" });
  },
  pause() {
    if (this.isLocal()) localPlayer.pause();
    else void post("/api/replay", { action: "pause" });
  },
  seek(index: number) {
    if (this.isLocal()) localPlayer.seek(index);
    else void post("/api/replay", { action: "seek", index });
  },
  step(delta: number) {
    if (this.isLocal()) {
      localPlayer.pause();
      localPlayer.seek(localPlayer.index + delta);
    } else void post("/api/replay", { action: "step", delta });
  },
  speed(s: number) {
    if (this.isLocal()) localPlayer.setSpeed(s);
    else void post("/api/replay", { action: "speed", speed: s });
  },
  async live() {
    if (this.isLocal()) {
      localPlayer.stop();
      useStore.getState().setLocalReplay(false);
      useStore.getState().setReplayMeta(null);
      useStore.getState().resetFrame();
      return;
    }
    await post("/api/replay", { action: "live" });
    useStore.getState().setReplayMeta(null);
  },
};

export const recorder = {
  start: () => post("/api/record", { action: "start" }),
  stop: () => post("/api/record", { action: "stop" }),
  save: (name: string) => post("/api/record", { action: "save", name }),
};
