"""Upgrade 4: runway approach corridors, corridor alerts, and the alert workflow (NEW / ACKNOWLEDGED / CLEARED).

Corridor geometry: the runway centre line has heading h (degrees clockwise from north) and length L.
Each end gets a rectangle 3 km long and 600 m wide extending outward along the centre line.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from typing import Any

from .contracts import Alert
from .geometry import point_in_polygon
from .sim.scenarios import CIRCUIT

LEVEL_RANK = {"advisory": 1, "caution": 2, "warning": 3}


@dataclass
class Runway:
    x: float = 0.0
    y: float = 0.0
    heading_deg: float = 90.0  # the default runway lies east-west, inside the restricted zone Z1
    length_m: float = 1800.0
    corridor_length_m: float = 3000.0
    corridor_width_m: float = 600.0


def _rect(cx: float, cy: float, ux: float, uy: float, start: float, length: float, half_w: float) -> list[list[float]]:
    """Rectangle from distance start to start+length along unit vector (ux, uy) from (cx, cy)."""
    px, py = -uy, ux  # perpendicular
    pts = []
    for d, s in ((start, -1), (start, 1), (start + length, 1), (start + length, -1)):
        pts.append([round(cx + ux * d + px * s * half_w, 1), round(cy + uy * d + py * s * half_w, 1)])
    return pts


def corridor_polygons(rw: Runway) -> list[dict[str, Any]]:
    h = math.radians(rw.heading_deg)
    ux, uy = math.sin(h), math.cos(h)
    half = rw.length_m / 2
    hw = rw.corridor_width_m / 2
    end_a = int(round(rw.heading_deg / 10.0)) % 36 or 36
    end_b = (end_a + 18 - 1) % 36 + 1
    return [
        # Aircraft landing on runway end_a approach from the opposite side (behind the threshold).
        {"id": f"APP{end_a:02d}", "type": "corridor", "polygon": _rect(rw.x, rw.y, -ux, -uy, half, rw.corridor_length_m, hw)},
        {"id": f"APP{end_b:02d}", "type": "corridor", "polygon": _rect(rw.x, rw.y, ux, uy, half, rw.corridor_length_m, hw)},
        {"id": "CIRCUIT", "type": "corridor", "polygon": [[float(x), float(y)] for x, y in CIRCUIT]},
    ]


@dataclass
class ZoneMonitor:
    """Dark (or unidentified) track inside a corridor -> warning; converging course into one -> advisory."""

    horizon_s: float = 60.0

    def process(self, tracks, corridors: list[dict[str, Any]]) -> list[Alert]:
        out: list[Alert] = []
        for trk in tracks:
            if not trk.is_confirmed or trk.klass in ("cooperative", "clutter_suspect") or trk.slow:
                continue
            x, y = float(trk.x[0]), float(trk.x[1])
            label = "DARK" if trk.klass == "dark" else "unidentified"
            for z in corridors:
                if point_in_polygon(x, y, z["polygon"]):
                    out.append(Alert(
                        id=f"ZC-{z['id']}-{trk.id}", level="warning", kind="zone", a=trk.id, x=x, y=y,
                        message=f"T{trk.id} ({label}, {trk.speed:.0f} m/s) inside approach corridor {z['id']}",
                        explain={"reason": f"T{trk.id} has no ADS-B and is inside corridor {z['id']} where aircraft "
                                           f"descend to land; position ({x:.0f}, {y:.0f}) m is inside the polygon."},
                    ))
                    continue
                # Converging: the straight-line prediction enters the corridor within the horizon.
                for k in range(1, int(self.horizon_s / 5) + 1):
                    px, py = x + float(trk.x[2]) * 5 * k, y + float(trk.x[3]) * 5 * k
                    if point_in_polygon(px, py, z["polygon"]):
                        out.append(Alert(
                            id=f"ZA-{z['id']}-{trk.id}", level="advisory", kind="zone", a=trk.id, tcpa_s=5.0 * k,
                            x=px, y=py,
                            message=f"T{trk.id} ({label}) heading into corridor {z['id']} in about {5 * k} s",
                            explain={"reason": f"At {trk.speed:.0f} m/s on heading {trk.heading:.0f}°, T{trk.id}'s "
                                               f"predicted path enters {z['id']} in about {5 * k} s."},
                        ))
                        break
        return out


@dataclass
class AlertRecord:
    id: str
    kind: str
    level: str
    state: str  # NEW, ACKNOWLEDGED, CLEARED
    first_t: float
    last_t: float
    message: str
    acked_level: str | None = None
    acked_t: float | None = None
    max_level: str = "advisory"


@dataclass
class AlertBook:
    """Alert workflow. Acknowledged alerts stop flashing, stay listed, and become NEW again if their level rises."""

    records: dict[str, AlertRecord] = field(default_factory=dict)

    def update(self, t: float, alerts: list[Alert]) -> list[Alert]:
        # One alert per id (conflict ids are per pair, so this is also one alert per pair).
        unique: dict[str, Alert] = {}
        for a in alerts:
            if a.id not in unique or LEVEL_RANK[a.level] > LEVEL_RANK[unique[a.id].level]:
                unique[a.id] = a
        for aid, a in unique.items():
            rec = self.records.get(aid)
            if rec is None or rec.state == "CLEARED":
                rec = AlertRecord(aid, a.kind, a.level, "NEW", t, t, a.message, max_level=a.level)
                self.records[aid] = rec
            else:
                if rec.state == "ACKNOWLEDGED" and LEVEL_RANK[a.level] > LEVEL_RANK[rec.acked_level or "advisory"]:
                    rec.state = "NEW"  # re-escalation
                rec.level, rec.last_t, rec.message = a.level, t, a.message
                if LEVEL_RANK[a.level] > LEVEL_RANK[rec.max_level]:
                    rec.max_level = a.level
            a.state = rec.state
        for aid, rec in self.records.items():
            if aid not in unique and rec.state != "CLEARED":
                rec.state = "CLEARED"
                rec.last_t = t
        return list(unique.values())

    def ack(self, aid: str, t: float) -> AlertRecord:
        rec = self.records.get(aid)
        if rec is None or rec.state == "CLEARED":
            raise KeyError(aid)
        rec.state, rec.acked_level, rec.acked_t = "ACKNOWLEDGED", rec.level, t
        return rec

    def log(self) -> list[dict[str, Any]]:
        return [vars(r).copy() for r in sorted(self.records.values(), key=lambda r: (r.first_t, r.id))]

    def csv(self) -> str:
        buf = io.StringIO()
        cols = ["id", "kind", "level", "max_level", "state", "first_t", "last_t", "acked_t", "message"]
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in self.log():
            w.writerow(r)
        return buf.getvalue()
