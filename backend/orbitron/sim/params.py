"""Sensor and environment parameters that can change live from the UI."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from typing import Any


@dataclass(frozen=True)
class SimParams:
    """Radar, clutter and ADS-B settings. Units: m, degrees, per-scan rates."""

    max_range: float = 15000.0
    min_range: float = 200.0
    scan_period: float = 2.0
    range_sigma: float = 30.0
    az_sigma_deg: float = 0.5
    pd: float = 0.9
    clutter_rate: float = 6.0
    range_bias: float = 0.0
    az_bias_deg: float = 0.0
    adsb_enabled: bool = True
    adsb_sigma: float = 10.0
    adsb_dropout: float = 0.0
    adsb_spoof: bool = False

    def updated(self, **changes: Any) -> "SimParams":
        """Return a copy with validated changes applied (unknown keys raise KeyError)."""
        names = {f.name for f in fields(self)}
        unknown = set(changes) - names
        if unknown:
            raise KeyError(f"unknown parameter(s): {sorted(unknown)}")
        new = replace(self, **changes)
        new.validate()
        return new

    def validate(self) -> None:
        if not (0.05 <= self.pd <= 1.0):
            raise ValueError("pd must be in [0.05, 1]")
        if not (0.0 <= self.clutter_rate <= 400.0):  # scale_500 uses 300
            raise ValueError("clutter_rate must be in [0, 400]")
        if not (0.0 < self.range_sigma <= 1000.0):
            raise ValueError("range_sigma must be in (0, 1000]")
        if not (0.0 < self.az_sigma_deg <= 10.0):
            raise ValueError("az_sigma_deg must be in (0, 10]")
        if not (0.0 <= self.adsb_dropout <= 1.0):
            raise ValueError("adsb_dropout must be in [0, 1]")
        if not (0.5 <= self.scan_period <= 10.0):
            raise ValueError("scan_period must be in [0.5, 10]")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
