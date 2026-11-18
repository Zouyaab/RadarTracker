"""Upgrade 5: track history export (CSV and GeoJSON)."""
from __future__ import annotations

import io
from collections import defaultdict
from typing import Any

from .importer import xy_to_latlon

# Nominal radar position used for GeoJSON when no real position was given (simulated data):
# SSUET, Karachi. Simulated tracks placed here are labelled simulated in the file properties.
DEFAULT_ORIGIN = (24.9156, 67.0921)
MAX_POINTS = 2000


class TrackLog:
    def __init__(self) -> None:
        self.points: dict[int, list[tuple[float, float, float, float, float]]] = defaultdict(list)
        self.meta: dict[int, dict[str, Any]] = {}

    def record(self, t: float, tracks) -> None:
        for trk in tracks:
            if not trk.is_confirmed:
                continue
            pts = self.points[trk.id]
            if len(pts) < MAX_POINTS:
                pts.append((t, float(trk.x[0]), float(trk.x[1]), float(trk.x[2]), float(trk.x[3])))
            self.meta[trk.id] = {"klass": trk.klass, "icao": trk.icao}

    def csv(self) -> str:
        buf = io.StringIO()
        buf.write("t,track_id,x,y,vx,vy,class,icao\n")
        rows = [(t, tid, x, y, vx, vy) for tid, pts in self.points.items() for t, x, y, vx, vy in pts]
        for t, tid, x, y, vx, vy in sorted(rows):
            m = self.meta.get(tid, {})
            buf.write(f"{t:.1f},{tid},{x:.1f},{y:.1f},{vx:.2f},{vy:.2f},{m.get('klass', '')},{m.get('icao') or ''}\n")
        return buf.getvalue()

    def geojson(self, lat0: float | None, lon0: float | None, data_source: str = "simulated") -> dict[str, Any]:
        origin = (lat0, lon0) if lat0 is not None and lon0 is not None else DEFAULT_ORIGIN
        feats = []
        for tid, pts in sorted(self.points.items()):
            if len(pts) < 2:
                continue
            coords = []
            for _, x, y, _, _ in pts:
                lat, lon = xy_to_latlon(x, y, *origin)
                coords.append([round(lon, 6), round(lat, 6)])
            m = self.meta.get(tid, {})
            feats.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {"track_id": tid, "class": m.get("klass"), "icao": m.get("icao"),
                               "t_start": pts[0][0], "t_end": pts[-1][0]},
            })
        return {"type": "FeatureCollection", "features": feats,
                "properties": {"radar_lat": origin[0], "radar_lon": origin[1], "data_source": data_source,
                               "nominal_origin": lat0 is None}}
