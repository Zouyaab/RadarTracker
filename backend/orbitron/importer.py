"""Upgrade 5: import recorded radar plots and ADS-B from CSV and run them through the same pipeline.

Plots CSV: header  t,range_m,az_deg   or   t,x,y   (one row per plot; rows sharing t form one scan)
ADS-B CSV: header  t,icao,lat,lon[,vx,vy]   or   t,icao,x,y[,vx,vy]
Latitude/longitude are converted to local east/north metres around the radar position with the
WGS-84 radii of curvature at the radar latitude (accurate to well under 0.1% within 50 km):
    x = (lon - lon0) * N cos(lat0),   y = (lat - lat0) * M
"""
from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .sim.params import SimParams
from .sim.scenarios import ZoneSpec
from .sim.simulator import AdsbMsg, RadarPlot, SimStep

WGS84_A = 6378137.0
WGS84_E2 = 6.69437999014e-3
MAX_ROWS = 200_000


class ImportFormatError(ValueError):
    """A CSV problem with a message meant for the operator."""


def radii(lat0_deg: float) -> tuple[float, float]:
    """Meridian radius M and prime-vertical radius N at latitude lat0."""
    s = math.sin(math.radians(lat0_deg))
    w = math.sqrt(1 - WGS84_E2 * s * s)
    return WGS84_A * (1 - WGS84_E2) / w**3, WGS84_A / w


def latlon_to_xy(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    m, n = radii(lat0)
    dlon = (lon - lon0 + 540.0) % 360.0 - 180.0
    return math.radians(dlon) * n * math.cos(math.radians(lat0)), math.radians(lat - lat0) * m


def xy_to_latlon(x: float, y: float, lat0: float, lon0: float) -> tuple[float, float]:
    m, n = radii(lat0)
    return lat0 + math.degrees(y / m), lon0 + math.degrees(x / (n * math.cos(math.radians(lat0))))


def _rows(text: str, what: str) -> tuple[list[str], list[dict[str, str]]]:
    text = text.lstrip("﻿").strip()
    if not text:
        raise ImportFormatError(f"{what}: the file is empty")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ImportFormatError(f"{what}: no header row")
    cols = [c.strip().lower() for c in reader.fieldnames]
    reader.fieldnames = cols
    rows = []
    for i, row in enumerate(reader, start=2):
        if i - 1 > MAX_ROWS:
            raise ImportFormatError(f"{what}: more than {MAX_ROWS} rows")
        rows.append({k: (v or "").strip() for k, v in row.items() if k})
    if not rows:
        raise ImportFormatError(f"{what}: header found but no data rows")
    return cols, rows


def _num(row: dict[str, str], key: str, line: int, what: str) -> float:
    try:
        v = float(row[key])
    except (KeyError, ValueError):
        raise ImportFormatError(f"{what}, line {line}: column '{key}' must be a number (got '{row.get(key, '')}')") from None
    if not math.isfinite(v):
        raise ImportFormatError(f"{what}, line {line}: column '{key}' is not finite")
    return v


def parse_plots(text: str) -> list[tuple[float, float, float]]:
    """Return (t, range_m, az_deg) rows."""
    what = "Plots CSV"
    cols, rows = _rows(text, what)
    polar = {"t", "range_m", "az_deg"} <= set(cols)
    cart = {"t", "x", "y"} <= set(cols)
    if not (polar or cart):
        raise ImportFormatError(f"{what}: header must be 't,range_m,az_deg' or 't,x,y' (found: {','.join(cols)})")
    out = []
    for i, row in enumerate(rows, start=2):
        t = _num(row, "t", i, what)
        if polar:
            r, az = _num(row, "range_m", i, what), _num(row, "az_deg", i, what)
            if r <= 0:
                raise ImportFormatError(f"{what}, line {i}: range_m must be positive")
        else:
            x, y = _num(row, "x", i, what), _num(row, "y", i, what)
            r, az = math.hypot(x, y), math.degrees(math.atan2(x, y))
        out.append((t, r, az % 360.0))
    times = [o[0] for o in out]
    if any(b < a for a, b in zip(times, times[1:])):
        raise ImportFormatError(f"{what}: rows must be sorted by t")
    if len(set(times)) < 2:
        raise ImportFormatError(f"{what}: need at least two scans (two different t values)")
    return out


def parse_adsb(text: str, radar_lat: float | None, radar_lon: float | None) -> list[AdsbMsg]:
    what = "ADS-B CSV"
    cols, rows = _rows(text, what)
    geo = {"t", "icao", "lat", "lon"} <= set(cols)
    cart = {"t", "icao", "x", "y"} <= set(cols)
    if not (geo or cart):
        raise ImportFormatError(f"{what}: header must be 't,icao,lat,lon[,vx,vy]' or 't,icao,x,y[,vx,vy]' (found: {','.join(cols)})")
    if geo and (radar_lat is None or radar_lon is None):
        raise ImportFormatError(f"{what}: lat/lon positions need the radar latitude and longitude")
    has_v = {"vx", "vy"} <= set(cols)
    raw: list[tuple[float, str, float, float, float | None, float | None]] = []
    for i, row in enumerate(rows, start=2):
        t = _num(row, "t", i, what)
        icao = row.get("icao", "")
        if not icao:
            raise ImportFormatError(f"{what}, line {i}: icao is empty")
        if geo:
            lat, lon = _num(row, "lat", i, what), _num(row, "lon", i, what)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ImportFormatError(f"{what}, line {i}: lat/lon out of range")
            x, y = latlon_to_xy(lat, lon, radar_lat, radar_lon)  # type: ignore[arg-type]
        else:
            x, y = _num(row, "x", i, what), _num(row, "y", i, what)
        vx = _num(row, "vx", i, what) if has_v and row.get("vx") else None
        vy = _num(row, "vy", i, what) if has_v and row.get("vy") else None
        raw.append((t, icao, x, y, vx, vy))
    # Missing velocities: difference consecutive reports of the same aircraft.
    last: dict[str, tuple[float, float, float]] = {}
    out = []
    for t, icao, x, y, vx, vy in sorted(raw, key=lambda r: r[0]):
        if vx is None or vy is None:
            p = last.get(icao)
            vx, vy = ((x - p[1]) / (t - p[0]), (y - p[2]) / (t - p[0])) if p and t > p[0] else (0.0, 0.0)
        last[icao] = (t, x, y)
        out.append(AdsbMsg(icao, t, x, y, vx, vy, -1))
    return out


@dataclass
class _Spec:
    name: str = "imported"
    title: str = "Imported data"
    description: str = "Recorded plots and ADS-B from CSV (no ground truth)"
    zones: list = field(default_factory=list)
    spoof: Any = None
    duration_s: float = math.inf


class ImportedSource:
    """Stands in for the Simulator: replays imported scans in order. No ground truth."""

    data_source = "imported"

    def __init__(self, plots: list[tuple[float, float, float]], adsb: list[AdsbMsg], params: SimParams,
                 zones: list[ZoneSpec] | None = None):
        scans: dict[float, list[tuple[float, float]]] = defaultdict(list)
        for t, r, az in plots:
            scans[t].append((r, az))
        self.times = sorted(scans)
        self.scans = scans
        self.adsb = sorted(adsb, key=lambda m: m.t)
        self.params = params
        self.spec = _Spec(zones=list(zones or []))
        self.seed = 0
        self.t0 = self.times[0]
        self.t = 0.0
        self.scan = 0
        self._next_plot = 1

    @property
    def scenario(self) -> str:
        return "imported"

    @property
    def finished(self) -> bool:
        return self.scan >= len(self.times)

    def set_params(self, **changes: Any) -> None:
        allowed = {k: v for k, v in changes.items() if k in ("range_sigma", "az_sigma_deg")}
        self.params = self.params.updated(**allowed)

    def step(self) -> SimStep:
        if self.finished:
            self.scan = 0  # loop the recording
        t_abs = self.times[self.scan]
        prev = self.times[self.scan - 1] if self.scan > 0 else -math.inf
        self.t = t_abs - self.t0
        plots = []
        for r, az in self.scans[t_abs]:
            a = math.radians(az)
            plots.append(RadarPlot(self._next_plot, r * math.sin(a), r * math.cos(a), r, az, "target", -1))
            self._next_plot += 1
        reports = [AdsbMsg(m.icao, m.t - self.t0, m.x, m.y, m.vx, m.vy, -1) for m in self.adsb if prev < m.t <= t_abs]
        step = SimStep(self.t, self.scan, [], plots, reports, list(self.spec.zones))
        self.scan += 1
        return step


def build_source(plots_csv: str, adsb_csv: str | None, radar_lat: float | None, radar_lon: float | None,
                 range_sigma: float, az_sigma_deg: float, max_range: float) -> ImportedSource:
    plots = parse_plots(plots_csv)
    adsb = parse_adsb(adsb_csv, radar_lat, radar_lon) if adsb_csv and adsb_csv.strip() else []
    times = sorted({p[0] for p in plots})
    period = float(sorted(b - a for a, b in zip(times, times[1:]))[len(times) // 2 - 1 if len(times) > 2 else 0])
    params = SimParams().updated(range_sigma=range_sigma, az_sigma_deg=az_sigma_deg, max_range=max_range,
                                 scan_period=min(max(period, 0.5), 10.0), clutter_rate=0.0,
                                 adsb_enabled=bool(adsb))
    return ImportedSource(plots, adsb, params)


# ---------- export ----------

def plots_csv_from_steps(steps: list[SimStep]) -> str:
    buf = io.StringIO()
    buf.write("t,range_m,az_deg\n")
    for s in steps:
        for p in s.plots:
            buf.write(f"{s.t:.3f},{p.range:.3f},{p.az:.6f}\n")
    return buf.getvalue()


def adsb_csv_from_steps(steps: list[SimStep]) -> str:
    buf = io.StringIO()
    buf.write("t,icao,x,y,vx,vy\n")
    for s in steps:
        for m in s.adsb:
            buf.write(f"{m.t:.3f},{m.icao},{m.x:.3f},{m.y:.3f},{m.vx:.3f},{m.vy:.3f}\n")
    return buf.getvalue()
