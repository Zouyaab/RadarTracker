"""Frame recording and replay.

The recorder keeps the last 2000 frames (compressed JSON, so a long session stays small in memory)
and can save a span to recordings/<name>.jsonl.gz: line 1 is a header {type: header, scenario,
seed, params, ...}, every following line is one Frame exactly as it was streamed.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import zlib
from collections import deque
from pathlib import Path
from typing import Any

RECORDINGS_DIR = Path(__file__).resolve().parents[2] / "recordings"
RING_SIZE = 2000
FORMAT_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def safe_name(name: str) -> str:
    if not _NAME_RE.match(name or ""):
        raise ValueError("recording name must be 1-64 letters, digits, '-' or '_'")
    return name


class FrameRing:
    """Last N streamed frames, stored zlib-compressed. Indexes are absolute frame numbers."""

    def __init__(self, size: int = RING_SIZE):
        self.buf: deque[bytes] = deque(maxlen=size)
        self.total = 0  # frames ever pushed
        self.session_start: int | None = None
        self.session_end: int | None = None

    def push(self, frame_json: str) -> None:
        self.buf.append(zlib.compress(frame_json.encode("utf-8"), 3))
        self.total += 1

    @property
    def first_index(self) -> int:
        return self.total - len(self.buf)

    def get(self, absolute_index: int) -> str:
        return zlib.decompress(self.buf[absolute_index - self.first_index]).decode("utf-8")

    def span(self, start: int | None = None, end: int | None = None) -> list[str]:
        lo = max(self.first_index, start if start is not None else self.first_index)
        hi = min(self.total, end if end is not None else self.total)
        return [self.get(i) for i in range(lo, hi)]

    def clear(self) -> None:
        self.buf.clear()
        self.total = 0
        self.session_start = self.session_end = None

    # Recording session markers (start/stop); save() uses the session or, without one, the whole ring.
    def start(self) -> None:
        self.session_start, self.session_end = self.total, None

    def stop(self) -> None:
        if self.session_start is not None:
            self.session_end = self.total

    @property
    def recording(self) -> bool:
        return self.session_start is not None and self.session_end is None

    def session_frames(self) -> list[str]:
        if self.session_start is None:
            return self.span()
        return self.span(self.session_start, self.session_end)


def header_for(frames: list[str], name: str) -> dict[str, Any]:
    first = json.loads(frames[0])
    last = json.loads(frames[-1])
    return {
        "type": "header", "version": FORMAT_VERSION, "name": name,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "scenario": first["scenario"], "seed": first["seed"], "params": first["params"],
        "n_frames": len(frames), "t_start": first["t"], "t_end": last["t"],
        "data_source": first.get("data_source", "simulated"),
    }


def save_recording(frames: list[str], name: str, directory: Path | None = None) -> Path:
    directory = directory or RECORDINGS_DIR
    if not frames:
        raise ValueError("nothing recorded yet")
    name = safe_name(name)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as f:
        f.write(json.dumps(header_for(frames, name)) + "\n")
        for fr in frames:
            f.write(fr + "\n")
    return path


def load_recording(name: str, directory: Path | None = None) -> tuple[dict[str, Any], list[str]]:
    directory = directory or RECORDINGS_DIR
    path = directory / f"{safe_name(name)}.jsonl.gz"
    if not path.exists():
        raise FileNotFoundError(name)
    with gzip.open(path, "rt", encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f if ln.strip()]
    header = json.loads(lines[0])
    if header.get("type") != "header":
        raise ValueError("not an Orbitron recording (missing header)")
    return header, lines[1:]


def list_recordings(directory: Path | None = None) -> list[dict[str, Any]]:
    directory = directory or RECORDINGS_DIR
    if not directory.exists():
        return []
    out = []
    for p in sorted(directory.glob("*.jsonl.gz")):
        try:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                header = json.loads(f.readline())
            header["size_kb"] = round(p.stat().st_size / 1024, 1)
            out.append(header)
        except Exception:
            continue
    return out


def alert_ticks(frames: list[str]) -> list[dict[str, Any]]:
    """Per frame, the highest alert level present (warning or caution), for the timeline."""
    ticks = []
    for i, fr in enumerate(frames):
        f = json.loads(fr)
        levels = {a["level"] for a in f.get("alerts", [])}
        level = "warning" if "warning" in levels else "caution" if "caution" in levels else None
        if level:
            ticks.append({"index": i, "scan": f["scan"], "t": f["t"], "level": level})
    return ticks


class ReplayState:
    """A loaded set of frames being replayed over the live WebSocket."""

    def __init__(self, name: str, frames: list[str], header: dict[str, Any] | None = None):
        self.name = name
        self.frames = frames
        self.header = header or {}
        self.index = 0
        self.playing = False
        self.speed = 1.0
        self._ticks: list[dict[str, Any]] | None = None

    @property
    def total(self) -> int:
        return len(self.frames)

    def seek(self, index: int) -> int:
        self.index = max(0, min(index, self.total - 1))
        return self.index

    def ticks(self) -> list[dict[str, Any]]:
        if self._ticks is None:
            self._ticks = alert_ticks(self.frames)
        return self._ticks

    def current_json(self) -> str:
        """The stored frame, tagged as replay. Every other byte of the frame is unchanged."""
        f = json.loads(self.frames[self.index])
        f["mode"] = "replay"
        f["replay"] = {"name": self.name, "index": self.index, "total": self.total,
                       "playing": self.playing, "speed": self.speed}
        f["running"], f["speed"] = self.playing, self.speed
        return json.dumps(f)
