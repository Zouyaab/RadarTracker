"""Upgrade 5: SBS-1 and OpenSky converters."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from convert_sbs import convert_opensky, convert_sbs  # noqa: E402

SBS = """MSG,4,1,1,4CA2D6,1,2024/05/01,12:00:00.000,2024/05/01,12:00:00.000,,,100,90,,,0,,,,,0
MSG,3,1,1,4CA2D6,1,2024/05/01,12:00:01.000,2024/05/01,12:00:01.000,,3000,,,24.9200,67.1000,,,,,,0
MSG,3,1,1,4CA2D6,1,2024/05/01,12:00:02.500,2024/05/01,12:00:02.500,,3000,,,24.9201,67.1010,,,,,,0
MSG,1,1,1,4CA2D6,1,2024/05/01,12:00:03.000,2024/05/01,12:00:03.000,PIA301,,,,,,,,,,,0
"""


def test_sbs():
    rows = convert_sbs(SBS.splitlines())
    assert [r[0] for r in rows] == [0.0, 1.5]
    t, icao, lat, lon, vx, vy = rows[0]
    assert icao == "4CA2D6" and lat == 24.92 and lon == 67.1
    assert abs(vx - 100 * 0.514444) < 1e-6 and abs(vy) < 1e-9  # 100 kt due east


def test_opensky():
    rows = convert_opensky([
        {"time": "1700000000", "icao24": "abc123", "lat": "24.9", "lon": "67.0", "velocity": "50", "heading": "0"},
        {"time": "1700000005", "icao24": "abc123", "lat": "", "lon": "", "velocity": "", "heading": ""},
    ])
    assert rows == [(0.0, "ABC123", 24.9, 67.0, 0.0, 50.0)]
