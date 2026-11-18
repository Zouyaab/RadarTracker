"""The data contract shared by backend and frontend (mirrored in frontend/src/types.ts).

One Frame is produced per radar scan and streamed over /ws/stream.
Units: metres, seconds, m/s; x east, y north, radar at the origin; angles in degrees clockwise from north.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TrackStatus = Literal["tentative", "confirmed", "coasting"]
TrackClass = Literal["cooperative", "dark", "clutter_suspect", "unknown"]
AlertLevel = Literal["advisory", "caution", "warning"]
AlertKind = Literal["conflict", "zone", "adsb_mismatch",
                    "track_lost", "track_recovered", "manoeuvre", "low_confidence", "system"]
TruthKind = Literal["glider", "light", "drone", "bird"]


class Plot(BaseModel):
    id: int
    x: float
    y: float
    range: float
    az: float
    kind: Literal["target", "clutter"] | None = None  # only in debug mode


class Adsb(BaseModel):
    icao: str
    x: float
    y: float
    vx: float
    vy: float


class TrackFlags(BaseModel):
    adsb_mismatch: bool = False
    restricted_zone: bool = False


class ModeProbs(BaseModel):
    cv: float
    ct: float
    mnv: float = 0.0


class Track(BaseModel):
    id: int
    status: TrackStatus
    klass: TrackClass
    icao: str | None = None
    x: float
    y: float
    vx: float
    vy: float
    speed: float
    heading: float
    turn_rate_dps: float = 0.0
    pos_cov: list[list[float]]
    mode_probs: ModeProbs
    age: float
    history: list[list[float]]
    predicted: list[list[float]]
    flags: TrackFlags
    quality: dict[str, Any] | None = None  # upgrade 3
    explain: dict[str, Any] | None = None  # upgrade 3


class Truth(BaseModel):
    id: int
    kind: TruthKind
    x: float
    y: float
    vx: float
    vy: float
    cooperative: bool


class Alert(BaseModel):
    id: str
    level: AlertLevel
    kind: AlertKind
    a: int | None = None
    b: int | None = None
    cpa_m: float | None = None
    tcpa_s: float | None = None
    prob: float | None = None
    x: float
    y: float
    message: str = ""
    explain: dict[str, Any] | None = None  # upgrade 3
    state: Literal["NEW", "ACKNOWLEDGED", "CLEARED"] | None = None  # upgrade 4 alert workflow


class Zone(BaseModel):
    id: str
    type: str
    polygon: list[list[float]]


class MetricValues(BaseModel):
    rmse_raw_m: float | None = None
    rmse_track_m: float | None = None
    improvement_pct: float | None = None
    detection_rate: float | None = None
    false_tracks: int = 0
    id_swaps: int = 0
    track_losses: int = 0
    dark_detected: int = 0
    dark_total: int = 0
    dark_delay_s: float | None = None
    dark_rmse_m: float | None = None  # upgrade 2: track error on dark (non-cooperative) targets
    mota: float | None = None  # CLEAR-MOT accuracy: 1 - (misses + false positives + ID switches) / objects
    idf1: float | None = None  # identity F1 over the whole run (cumulative only)
    tracker_ms: float = 0.0
    confirmed_tracks: int = 0
    scans: int = 0


class Metrics(MetricValues):
    window: MetricValues = Field(default_factory=MetricValues)


class Params(BaseModel):
    range_sigma: float
    az_sigma_deg: float
    pd: float
    clutter_rate: float
    adsb_enabled: bool
    adsb_spoof: bool
    adsb_dropout: float
    scan_period: float
    max_range: float
    range_bias: float = 0.0  # upgrade 2: injected (simulated) radar bias, ground truth
    az_bias_deg: float = 0.0


class ReplayInfo(BaseModel):
    name: str
    index: int
    total: int
    playing: bool
    speed: float


class Frame(BaseModel):
    t: float
    scan: int
    scenario: str
    seed: int
    running: bool = True
    speed: float = 1.0
    mode: Literal["live", "replay"] = "live"  # upgrade 1 (optional, additive)
    replay: ReplayInfo | None = None
    calibration: dict[str, Any] | None = None  # upgrade 2: bias estimate state
    data_source: Literal["simulated", "imported"] = "simulated"  # upgrade 5
    consistency: dict[str, Any] | None = None  # upgrade 5: truth-free metrics for imported data
    params: Params
    plots: list[Plot]
    adsb: list[Adsb]
    tracks: list[Track]
    truth: list[Truth]
    alerts: list[Alert]
    zones: list[Zone]
    metrics: Metrics


class ControlRequest(BaseModel):
    action: Literal["play", "pause", "reset", "step"] | None = None
    speed: float | None = Field(default=None, ge=0.25, le=16.0)


class ParamsUpdate(BaseModel):
    range_sigma: float | None = Field(default=None, gt=0, le=1000)
    az_sigma_deg: float | None = Field(default=None, gt=0, le=10)
    pd: float | None = Field(default=None, ge=0.05, le=1.0)
    clutter_rate: float | None = Field(default=None, ge=0, le=200)
    adsb_enabled: bool | None = None
    adsb_spoof: bool | None = None
    adsb_dropout: float | None = Field(default=None, ge=0, le=1)
    range_bias: float | None = Field(default=None, ge=-500, le=500)  # upgrade 2: inject radar bias
    az_bias_deg: float | None = Field(default=None, ge=-5, le=5)


class ImportRequest(BaseModel):
    plots_csv: str = Field(min_length=1, max_length=20_000_000)
    adsb_csv: str | None = Field(default=None, max_length=20_000_000)
    radar_lat: float | None = Field(default=None, ge=-90, le=90)
    radar_lon: float | None = Field(default=None, ge=-180, le=180)
    range_sigma: float = Field(default=30.0, gt=0, le=1000)
    az_sigma_deg: float = Field(default=0.5, gt=0, le=10)
    max_range: float = Field(default=15000.0, gt=1000, le=400000)


class RunwayRequest(BaseModel):
    x: float | None = Field(default=None, ge=-10000, le=10000)
    y: float | None = Field(default=None, ge=-10000, le=10000)
    heading_deg: float | None = Field(default=None, ge=0, lt=360)
    length_m: float | None = Field(default=None, ge=300, le=5000)


class CalibrationRequest(BaseModel):
    enabled: bool
    reset: bool = False


class RecordRequest(BaseModel):
    action: Literal["start", "stop", "save", "clear"]
    name: str | None = None


class ReplayRequest(BaseModel):
    action: Literal["load", "play", "pause", "seek", "speed", "live", "step"]
    name: str | None = None  # recording name; "__buffer__" replays the in-memory ring
    index: int | None = None
    delta: int | None = None
    speed: float | None = Field(default=None, ge=0.25, le=16.0)


class ScenarioRequest(BaseModel):
    name: str
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    params: ParamsUpdate | None = None
