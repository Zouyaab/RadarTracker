"""Convert real ADS-B logs to Orbitron's ADS-B CSV (t,icao,lat,lon,vx,vy).

    python scripts/convert_sbs.py sbs  input.sbs   output.csv     # dump1090 SBS-1 / BaseStation (port 30003)
    python scripts/convert_sbs.py opensky input.csv output.csv    # OpenSky state vectors CSV

SBS-1: MSG,3 carries lat/lon; MSG,4 carries ground speed (knots) and track (degrees). The last velocity
seen for an aircraft is attached to its next position. t = seconds since the first message.
OpenSky: columns time, icao24, lat, lon, velocity (m/s), heading (degrees) are used.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import sys

KNOT = 0.514444


def _vel(speed_ms: float, track_deg: float) -> tuple[float, float]:
    h = math.radians(track_deg)
    return speed_ms * math.sin(h), speed_ms * math.cos(h)


def convert_sbs(lines) -> list[tuple[float, str, float, float, float | None, float | None]]:
    out, vel, t0 = [], {}, None
    for ln in lines:
        f = ln.strip().split(",")
        if len(f) < 16 or f[0] != "MSG":
            continue
        icao = f[4].strip().upper()
        try:
            ts = dt.datetime.strptime(f"{f[6]} {f[7]}", "%Y/%m/%d %H:%M:%S.%f").timestamp()
        except ValueError:
            continue
        if f[1] == "4" and f[12] and f[13]:
            vel[icao] = _vel(float(f[12]) * KNOT, float(f[13]))
        elif f[1] == "3" and f[14] and f[15]:
            t0 = ts if t0 is None else t0
            vx, vy = vel.get(icao, (None, None))
            out.append((ts - t0, icao, float(f[14]), float(f[15]), vx, vy))
    return out


def convert_opensky(rows) -> list[tuple[float, str, float, float, float | None, float | None]]:
    out, t0 = [], None
    for r in rows:
        if not r.get("lat") or not r.get("lon") or not r.get("time"):
            continue
        t = float(r["time"])
        t0 = t if t0 is None else t0
        vx = vy = None
        if r.get("velocity") and r.get("heading"):
            vx, vy = _vel(float(r["velocity"]), float(r["heading"]))
        out.append((t - t0, r["icao24"].upper(), float(r["lat"]), float(r["lon"]), vx, vy))
    return out


def write(rows, path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["t", "icao", "lat", "lon", "vx", "vy"])
        for t, icao, lat, lon, vx, vy in sorted(rows):
            w.writerow([f"{t:.2f}", icao, f"{lat:.6f}", f"{lon:.6f}", "" if vx is None else f"{vx:.2f}", "" if vy is None else f"{vy:.2f}"])


def main() -> None:
    if len(sys.argv) != 4 or sys.argv[1] not in ("sbs", "opensky"):
        sys.exit(__doc__)
    kind, src, dst = sys.argv[1:]
    with open(src, encoding="utf-8", errors="replace") as f:
        rows = convert_sbs(f) if kind == "sbs" else convert_opensky(csv.DictReader(f))
    write(rows, dst)
    print(f"{len(rows)} positions written to {dst}")


if __name__ == "__main__":
    main()
