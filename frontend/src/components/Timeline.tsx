import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Circle, History, Pause, Play, Radio, Save, SkipBack, SkipForward } from "lucide-react";
import { useStore } from "../store";
import { fmtTime } from "../format";
import { localPlayer, recorder, replay } from "../replay/controller";
import { fetchStaticIndex, jumpToAlert, type StaticRecording } from "../replay/recording";

interface ServerRecording {
  name: string;
  scenario: string;
  seed: number;
  n_frames: number;
}

/** Bottom bar: record / save / load, and a scrubber with alert ticks while replaying. */
export function Timeline() {
  const frame = useStore((s) => s.frame);
  const conn = useStore((s) => s.conn);
  const meta = useStore((s) => s.replayMeta);
  const serverOn = useStore((s) => s.features.replay === true) && conn === "live";
  const [serverRecs, setServerRecs] = useState<ServerRecording[]>([]);
  const [staticRecs, setStaticRecs] = useState<StaticRecording[]>([]);
  const [recording, setRecording] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [drag, setDrag] = useState<number | null>(null);

  const info = frame?.replay ?? null;
  const inReplay = frame?.mode === "replay" && info !== null;

  const refresh = async () => {
    setStaticRecs(await fetchStaticIndex());
    if (serverOn) {
      try {
        const r = await fetch("/api/recordings");
        if (r.ok) setServerRecs((await r.json()) as ServerRecording[]);
      } catch {
        /* offline: static recordings only */
      }
    }
  };
  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverOn]);

  // A screen that joins a server replay part-way through fetches the alert ticks itself.
  const replayName = frame?.mode === "replay" ? frame.replay?.name : undefined;
  useEffect(() => {
    if (!replayName || meta || useStore.getState().localReplay) return;
    fetch("/api/replay/timeline")
      .then((r) => (r.ok ? r.json() : null))
      .then((tl) => tl && useStore.getState().setReplayMeta({ ticks: tl.ticks, source: "server", name: tl.name }))
      .catch(() => undefined);
  }, [replayName, meta]);

  // Arrow keys step one scan while replaying.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "SELECT") return;
      if (useStore.getState().frame?.mode !== "replay") return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        replay.step(-1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        replay.step(1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const onLoad = (value: string) => {
    if (!value) return;
    const [kind, name] = value.split(":", 2);
    if (kind === "server") void replay.loadServer(name);
    else if (kind === "buffer") void replay.loadServer("__buffer__");
    else {
      const rec = staticRecs.find((r) => r.name === name);
      if (rec) void replay.loadLocal(rec.name, rec.file);
    }
  };

  const toggleRec = async () => {
    const r = recording ? await recorder.stop() : await recorder.start();
    if (r) setRecording(Boolean(r.recording));
  };
  const save = async () => {
    const name = saveName.trim() || `rec_${frame?.scenario ?? "run"}_${Date.now() % 100000}`;
    const r = await recorder.save(name);
    if (r) {
      setRecording(false);
      setSaveName("");
      useStore.getState().showToast(`Saved recordings/${String(r.saved)} (${String(r.frames)} scans)`);
      void refresh();
    }
  };

  const total = info?.total ?? 0;
  const index = drag ?? info?.index ?? 0;
  const ticks = meta?.ticks ?? [];
  const jump = (dir: 1 | -1) => {
    const i = jumpToAlert(ticks, info?.index ?? 0, dir);
    if (i !== null) replay.seek(i);
  };

  return (
    <div className="flex items-center gap-3 border-t border-ink-700 bg-ink-900 px-3 py-1.5" data-testid="timeline">
      {inReplay ? (
        <span className="rounded border border-advisory/60 bg-advisory/15 px-2 py-0.5 font-mono text-[11px] font-bold tracking-widest text-advisory" data-testid="replay-badge">
          REPLAY{meta?.source === "local" ? " · OFFLINE FILE" : ""}
        </span>
      ) : (
        <span className="flex items-center gap-1 font-mono text-[11px] text-slate-400">
          <Radio className="h-3.5 w-3.5 text-phosphor" aria-hidden /> LIVE
        </span>
      )}

      {serverOn && !inReplay && (
        <>
          <button
            onClick={toggleRec}
            title={recording ? "Stop recording" : "Start a recording (the last 2000 scans are always buffered)"}
            className={`flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] ${recording ? "border-warning/70 bg-warning/15 text-warning" : "border-ink-600 text-slate-300 hover:bg-ink-800"}`}
          >
            <Circle className={`h-3 w-3 ${recording ? "animate-pulseDot fill-current" : ""}`} aria-hidden /> {recording ? "Recording" : "Rec"}
          </button>
          <input
            aria-label="Recording name"
            value={saveName}
            onChange={(e) => setSaveName(e.target.value.replace(/[^A-Za-z0-9_-]/g, ""))}
            placeholder="name"
            className="w-24 rounded border border-ink-600 bg-ink-850 px-1.5 py-0.5 font-mono text-[11px] text-slate-200"
          />
          <button onClick={save} className="flex items-center gap-1 rounded border border-ink-600 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-ink-800" title="Save the recording (or the whole buffer) to recordings/">
            <Save className="h-3 w-3" aria-hidden /> Save
          </button>
          <button onClick={() => onLoad("buffer:")} className="flex items-center gap-1 rounded border border-ink-600 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-ink-800" title="Scrub back through the last scans">
            <History className="h-3 w-3" aria-hidden /> Scrub back
          </button>
        </>
      )}

      <select
        aria-label="Load recording"
        data-testid="load-recording"
        value=""
        onChange={(e) => onLoad(e.target.value)}
        onFocus={() => void refresh()}
        className="rounded border border-ink-600 bg-ink-850 px-1.5 py-0.5 text-[11px] text-slate-300"
      >
        <option value="">Load recording…</option>
        {serverOn && serverRecs.length > 0 && (
          <optgroup label="Saved on server">
            {serverRecs.map((r) => (
              <option key={`s-${r.name}`} value={`server:${r.name}`}>{r.name} ({r.scenario}, seed {r.seed})</option>
            ))}
          </optgroup>
        )}
        {staticRecs.length > 0 && (
          <optgroup label="Backup demos (play in browser, no server needed)">
            {staticRecs.map((r) => (
              <option key={`l-${r.name}`} value={`local:${r.name}`}>{r.name} ({r.n_frames} scans)</option>
            ))}
          </optgroup>
        )}
      </select>

      {inReplay && info && (
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <button aria-label="Previous alert" title="Previous alert" onClick={() => jump(-1)} className="text-slate-300 hover:text-white"><SkipBack className="h-4 w-4" /></button>
          <button aria-label="Step back" title="Step back (left arrow)" onClick={() => replay.step(-1)} className="text-slate-300 hover:text-white"><ChevronLeft className="h-4 w-4" /></button>
          <button
            aria-label={info.playing ? "Pause replay" : "Play replay"}
            data-testid="replay-play"
            onClick={() => (info.playing ? replay.pause() : replay.play())}
            className="rounded border border-advisory/60 bg-advisory/15 p-1 text-advisory hover:bg-advisory/25"
          >
            {info.playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
          </button>
          <button aria-label="Step forward" title="Step forward (right arrow)" onClick={() => replay.step(1)} className="text-slate-300 hover:text-white"><ChevronRight className="h-4 w-4" /></button>
          <button aria-label="Next alert" title="Next alert" onClick={() => jump(1)} className="text-slate-300 hover:text-white"><SkipForward className="h-4 w-4" /></button>

          <div className="relative h-6 min-w-0 flex-1">
            <div className="pointer-events-none absolute inset-x-[7px] top-0 h-2">
              {ticks.map((t) => (
                <span
                  key={t.index}
                  data-testid={`tick-${t.level}`}
                  className={`absolute top-0 h-2 w-[2px] ${t.level === "warning" ? "bg-warning" : "bg-caution"}`}
                  style={{ left: `${total > 1 ? (t.index / (total - 1)) * 100 : 0}%` }}
                />
              ))}
            </div>
            <input
              type="range"
              aria-label="Replay position"
              data-testid="scrubber"
              min={0}
              max={Math.max(total - 1, 0)}
              value={index}
              onChange={(e) => setDrag(Number(e.target.value))}
              onMouseUp={() => {
                if (drag !== null) replay.seek(drag);
                setDrag(null);
              }}
              onKeyUp={() => {
                if (drag !== null) replay.seek(drag);
                setDrag(null);
              }}
              className="absolute inset-x-0 bottom-0 w-full accent-[#7aa7ff]"
            />
          </div>
          <span className="shrink-0 font-mono text-[11px] text-slate-400" data-testid="replay-pos">
            {index + 1}/{total} · T+{fmtTime(frame?.t ?? 0)}
          </span>
          <select
            aria-label="Replay speed"
            value={info.speed}
            onChange={(e) => replay.speed(Number(e.target.value))}
            className="rounded border border-ink-600 bg-ink-850 px-1 py-0.5 font-mono text-[11px] text-slate-300"
          >
            {[0.5, 1, 2, 4, 8].map((s) => (
              <option key={s} value={s}>{s}x</option>
            ))}
          </select>
          <button
            onClick={() => void replay.live()}
            data-testid="go-live"
            className="rounded border border-phosphor/50 bg-phosphor/15 px-2 py-0.5 text-[11px] font-semibold text-phosphor hover:bg-phosphor/25"
          >
            {meta?.source === "local" && conn !== "live" ? "Stop" : "Live"}
          </button>
        </div>
      )}
      {!inReplay && <span className="ml-auto truncate text-[10px] text-slate-500">{localPlayer.frames.length ? "" : "Recordings replay through the same console. Arrow keys step while replaying."}</span>}
    </div>
  );
}
