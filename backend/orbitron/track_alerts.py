"""Track-event alerts: target lost, target recovered, unexpected manoeuvre, low tracking confidence.

Lost:       a confirmed track was deleted after 3 missed scans (kept listed for 10 s; recovery runs 60 s).
Recovered:  a new track matched a lost one and took back its ID (listed for 6 s).
Manoeuvre:  the IMM turn + manoeuvre probability jumps from below 0.4 to above 0.6 (listed for 6 s).
Low confidence: track quality below 50/100 for 2 scans in a row (listed while it lasts).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import Alert

LOST_HOLD_S = 10.0
EVENT_HOLD_S = 6.0
LOW_CONFIDENCE = 50.0  # quality score below which a confirmed track raises an alert (2 scans in a row)


@dataclass
class TrackEventMonitor:
    held: dict[str, tuple[float, Alert]] = field(default_factory=dict)  # alert id -> (expiry t, alert)
    prev_mnv: dict[int, float] = field(default_factory=dict)
    low_q: dict[int, int] = field(default_factory=dict)

    def process(self, tracker, t: float, max_range: float, quality_of) -> list[Alert]:
        for tid in tracker.deleted:
            lt = tracker.lost.get(tid)
            if lt is None:
                continue
            edge = lt["range"] > 0.93 * max_range
            name = f"T{tid}" + (f" {lt['icao']}" if lt.get("icao") else (" DARK" if lt.get("klass") == "dark" else ""))
            msg = (f"{name} left radar coverage at {lt['range'] / 1000:.1f} km" if edge else
                   f"{name} lost: no plot for {tracker.cfg.max_misses} scans at {lt['range'] / 1000:.1f} km; "
                   f"searching {tracker.cfg.recovery_window_s:.0f} s to recover it")
            x, y = float(lt["x"][0]), float(lt["x"][1])
            self.held[f"L-{tid}"] = (t + LOST_HOLD_S, Alert(
                id=f"L-{tid}", level="advisory" if edge else "caution", kind="track_lost", a=tid, x=x, y=y, message=msg,
                explain={"reason": msg}))
        for ev in tracker.recovered:
            self.held.pop(f"L-{ev['id']}", None)
            trk = tracker.tracks.get(ev["id"])
            if trk is None:
                continue
            msg = f"T{ev['id']} recovered after a {ev['gap_s']:.0f} s gap: same target, same ID (match d² = {ev['d2']:.1f})"
            self.held[f"R-{ev['id']}"] = (t + EVENT_HOLD_S, Alert(
                id=f"R-{ev['id']}", level="advisory", kind="track_recovered", a=ev["id"],
                x=float(trk.x[0]), y=float(trk.x[1]), message=msg, explain={"reason": msg}))

        out: list[Alert] = []
        alive = set(tracker.tracks)
        for tid, trk in tracker.tracks.items():
            if not trk.is_confirmed or trk.klass == "clutter_suspect" or trk.slow:
                continue
            mp = trk.filt.mode_probs
            mnv = float(mp[1] + mp[2])
            prev = self.prev_mnv.get(tid)
            self.prev_mnv[tid] = mnv
            if prev is not None and prev < 0.4 and mnv > 0.6:
                msg = (f"T{tid} unexpected manoeuvre: turn/manoeuvre model probability {prev:.0%} -> {mnv:.0%}, "
                       f"now {trk.speed:.0f} m/s heading {trk.heading:.0f}°")
                self.held[f"MV-{tid}"] = (t + EVENT_HOLD_S, Alert(
                    id=f"MV-{tid}", level="caution" if trk.klass == "dark" else "advisory", kind="manoeuvre", a=tid,
                    x=float(trk.x[0]), y=float(trk.x[1]), message=msg, explain={"reason": msg}))
            q = quality_of(trk, t)
            self.low_q[tid] = self.low_q.get(tid, 0) + 1 if q["score"] < LOW_CONFIDENCE else 0
            if self.low_q[tid] >= 2:
                msg = (f"T{tid} low tracking confidence {q['score']:.0f}/100: {q['hits']}/{q['window']} recent scans had a "
                       f"plot, position sigma {q['sigma_m']:.0f} m")
                out.append(Alert(id=f"Q-{tid}", level="advisory", kind="low_confidence", a=tid,
                                 x=float(trk.x[0]), y=float(trk.x[1]), message=msg, explain={"reason": msg}))
        for tid in [k for k in self.prev_mnv if k not in alive]:
            self.prev_mnv.pop(tid, None)
            self.low_q.pop(tid, None)
        for aid in [k for k, (exp, _) in self.held.items() if exp < t]:
            del self.held[aid]
        out += [a for _, a in self.held.values()]
        return out
