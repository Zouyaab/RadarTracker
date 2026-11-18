"""Scenario registry: target layouts, restricted zones and parameter overrides.

Layouts are deterministic; the seed only drives noise, clutter and erratic motion,
so the same scenario with a new seed is a fresh Monte Carlo sample of the same story.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .motion import (
    ConstantVelocity,
    CoordinatedTurn,
    ErraticWalk,
    MotionModel,
    WaypointCircuit,
    velocity,
)


@dataclass
class Target:
    """One true object in the sky."""

    id: int
    kind: str  # glider, light, drone, bird
    cooperative: bool
    state: np.ndarray
    model: MotionModel
    icao: str | None = None
    t_start: float = 0.0
    t_end: float = math.inf
    pd_scale: float = 1.0

    def active(self, t: float) -> bool:
        return self.t_start <= t <= self.t_end


@dataclass
class ZoneSpec:
    id: str
    type: str
    polygon: list[list[float]]


@dataclass
class SpoofSpec:
    """ADS-B spoof: reported position drifts away from truth at rate_mps after t_start."""

    truth_id: int
    t_start: float = 40.0
    rate_mps: float = 25.0
    direction_deg: float = 45.0
    max_offset_m: float = 3000.0


@dataclass
class ScenarioSpec:
    name: str
    title: str
    description: str
    targets: list[Target]
    zones: list[ZoneSpec]
    params: dict[str, Any] = field(default_factory=dict)
    spoof: SpoofSpec | None = None
    duration_s: float = 360.0


RUNWAY_ZONE = ZoneSpec(
    id="Z1",
    type="restricted",
    polygon=[[-1600.0, -650.0], [1600.0, -650.0], [1600.0, 650.0], [-1600.0, 650.0]],
)

CIRCUIT = [(-3800.0, -2600.0), (-3800.0, 2600.0), (3800.0, 2600.0), (3800.0, -2600.0)]


def _state(x: float, y: float, speed: float, heading_deg: float) -> np.ndarray:
    vx, vy = velocity(speed, heading_deg)
    return np.array([x, y, vx, vy], dtype=float)


def crossing_pair(
    meet: tuple[float, float],
    heading_a: float,
    heading_b: float,
    speed_a: float,
    speed_b: float,
    miss_m: float,
    t_cpa: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Initial states for two straight-flying targets whose closest approach is miss_m at t_cpa.

    At t_cpa, B sits at A + miss * n where n is perpendicular to the relative velocity,
    so d/dt |pB - pA| = 0 there and the separation is exactly miss_m.
    """
    va = np.array(velocity(speed_a, heading_a))
    vb = np.array(velocity(speed_b, heading_b))
    dv = vb - va
    n = np.array([dv[1], -dv[0]]) / np.linalg.norm(dv)
    pa = np.array(meet, dtype=float)
    pb = pa + miss_m * n
    sa = np.concatenate([pa - va * t_cpa, va])
    sb = np.concatenate([pb - vb * t_cpa, vb])
    return sa, sb


def _glider_circling(tid: int) -> Target:
    radius, speed = 260.0, 25.0
    return Target(tid, "glider", False, _state(-5200.0, 6200.0, speed, 90.0), CoordinatedTurn(omega=speed / radius))


def _circuit_aircraft(tid: int, icao: str = "AP-BKL") -> Target:
    return Target(
        tid, "light", True, _state(-3800.0, -2600.0, 55.0, 0.0), WaypointCircuit(list(CIRCUIT), speed=55.0), icao=icao
    )


def _drone(tid: int, center: tuple[float, float] = (6200.0, -5200.0)) -> Target:
    return Target(tid, "drone", False, _state(center[0], center[1], 12.0, 200.0), ErraticWalk(12.0, center, 1100.0))


def _birds(tid: int, center: tuple[float, float] = (2600.0, 4600.0)) -> Target:
    return Target(
        tid,
        "bird",
        False,
        _state(center[0], center[1], 2.5, 30.0),
        ErraticWalk(2.5, center, 450.0, turn_sigma=0.6),
        pd_scale=0.75,
    )


def _transits(first_id: int) -> list[Target]:
    return [
        Target(first_id, "light", True, _state(-12000.0, -8000.0, 70.0, 60.0), ConstantVelocity(), icao="AP-EDA"),
        Target(first_id + 1, "light", True, _state(11000.0, -6000.0, 65.0, 300.0), ConstantVelocity(), icao="AP-FRZ"),
    ]


def build_normal() -> ScenarioSpec:
    targets = [_glider_circling(1), _circuit_aircraft(2), _drone(3), *_transits(4), _birds(6)]
    return ScenarioSpec(
        "normal",
        "Normal day",
        "Circling glider, circuit traffic, a drone, two transits and a bird flock.",
        targets,
        [RUNWAY_ZONE],
    )


def build_crossing() -> ScenarioSpec:
    sa, sb = crossing_pair((3000.0, 4000.0), 80.0, 110.0, 60.0, 60.0, miss_m=150.0, t_cpa=60.0)
    targets = [
        Target(1, "light", True, sa, ConstantVelocity(), icao="AP-CRA"),
        Target(2, "light", True, sb, ConstantVelocity(), icao="AP-CRB"),
        _circuit_aircraft(3),
        _drone(4),
        _birds(5),
    ]
    return ScenarioSpec(
        "crossing",
        "Crossing aircraft",
        "Two aircraft cross at 30 degrees with a true closest approach of 150 m at t = 60 s.",
        targets,
        [RUNWAY_ZONE],
    )


def build_heavy_clutter() -> ScenarioSpec:
    spec = build_normal()
    spec.name, spec.title = "heavy_clutter", "Heavy clutter"
    spec.description = "Normal traffic with four times the clutter and Pd 0.8."
    spec.params = {"clutter_rate": 24.0, "pd": 0.8}
    return spec


def build_dark_glider_conflict() -> ScenarioSpec:
    sg, sl = crossing_pair((-4000.0, 3000.0), 0.0, 270.0, 25.0, 55.0, miss_m=200.0, t_cpa=60.0)
    targets = [
        Target(1, "glider", False, sg, ConstantVelocity()),
        Target(2, "light", True, sl, ConstantVelocity(), icao="AP-GLX"),
        _circuit_aircraft(3),
        _drone(4),
        _birds(5),
    ]
    return ScenarioSpec(
        "dark_glider_conflict",
        "Dark glider conflict",
        "A glider with no transponder passes 200 m from a cooperative aircraft at t = 60 s.",
        targets,
        [RUNWAY_ZONE],
    )


def build_drone_incursion() -> ScenarioSpec:
    intruder = Target(
        1,
        "drone",
        False,
        _state(1500.0, 1900.0, 18.0, 220.0),
        WaypointCircuit([(300.0, 150.0), (-900.0, -250.0), (-5000.0, -4200.0)], speed=18.0, loop=False,
                        max_turn_rate=math.radians(20.0), capture_m=120.0),
    )
    targets = [intruder, _circuit_aircraft(2), _glider_circling(3), *_transits(4), _birds(6)]
    return ScenarioSpec(
        "drone_incursion",
        "Drone incursion",
        "A dark drone flies into the restricted zone around the runway.",
        targets,
        [RUNWAY_ZONE],
    )


def build_adsb_spoof() -> ScenarioSpec:
    spec = build_normal()
    spec.name, spec.title = "adsb_spoof", "ADS-B spoofing"
    spec.description = "The circuit aircraft's ADS-B position starts drifting away from where radar sees it."
    spec.params = {"adsb_spoof": True}
    spec.spoof = SpoofSpec(truth_id=2)
    return spec


def build_stress() -> ScenarioSpec:
    spec = build_crossing()
    spec.name, spec.title = "stress", "Stress test"
    spec.description = "Crossing traffic with double noise, Pd 0.75, triple clutter and 30% ADS-B dropout."
    spec.params = {"range_sigma": 60.0, "az_sigma_deg": 1.0, "pd": 0.75, "clutter_rate": 18.0, "adsb_dropout": 0.3}
    return spec


def build_swarm() -> ScenarioSpec:
    """40 targets on a ring, for load testing; layout fixed, motion seeded."""
    targets: list[Target] = []
    for i in range(40):
        ang = 2 * math.pi * i / 40
        r = 4000.0 + 900.0 * (i % 7)
        x, y = r * math.sin(ang), r * math.cos(ang)
        hdg = (math.degrees(ang) + 90.0 + 25.0 * (i % 3)) % 360
        coop = i % 3 != 0
        model: MotionModel = CoordinatedTurn(omega=0.02 * (1 if i % 2 else -1)) if i % 4 == 0 else ConstantVelocity()
        targets.append(
            Target(i + 1, "light" if coop else "drone", coop, _state(x, y, 30.0 + (i % 5) * 8.0, hdg), model,
                   icao=f"AP-S{i:02d}" if coop else None)
        )
    return ScenarioSpec("swarm", "Busy sky (40 targets)", "Forty targets for load testing.", targets, [RUNWAY_ZONE])


def build_busy_terminal() -> ScenarioSpec:
    """Eight ADS-B aircraft (circuit plus seven transits) and two dark targets: busy airspace for calibration."""
    transits = [
        (-11000.0, 2000.0, 65.0, 95.0), (9000.0, 9000.0, 70.0, 225.0), (-6000.0, -11000.0, 60.0, 20.0),
        (12000.0, -3000.0, 75.0, 280.0), (2000.0, 12500.0, 55.0, 170.0), (-9000.0, 9000.0, 68.0, 130.0),
        (6000.0, -11000.0, 62.0, 340.0),
    ]
    targets = [_circuit_aircraft(1)]
    for i, (x, y, v, h) in enumerate(transits):
        targets.append(Target(2 + i, "light", True, _state(x, y, v, h), ConstantVelocity(), icao=f"AP-T{i + 1:02d}"))
    targets += [_glider_circling(9), _drone(10), _birds(11)]
    return ScenarioSpec(
        "busy_terminal",
        "Busy terminal airspace",
        "Eight ADS-B aircraft plus a dark glider and a drone: enough cooperative traffic to calibrate the radar quickly.",
        targets,
        [RUNWAY_ZONE],
    )


def build_scale(n: int) -> Callable[[], ScenarioSpec]:
    """Upgrade 6: n straight-flying targets spread over 2-14 km, clutter proportional to n (0.6 per target)."""

    def build() -> ScenarioSpec:
        rng = np.random.default_rng(1000 + n)  # fixed layout per size
        targets = []
        for i in range(n):
            r = 2000.0 + 12000.0 * math.sqrt(rng.random())
            a = 2 * math.pi * rng.random()
            coop = i % 3 != 0
            targets.append(Target(
                i + 1, "light" if coop else "drone", coop,
                _state(r * math.sin(a), r * math.cos(a), 25.0 + 55.0 * rng.random(), 360.0 * rng.random()),
                ConstantVelocity(), icao=f"SC{i:04d}" if coop else None,
            ))
        return ScenarioSpec(f"scale_{n}", f"Scale test ({n} targets)", f"{n} targets with {0.6 * n:.0f} clutter plots per scan.",
                            targets, [RUNWAY_ZONE], params={"clutter_rate": 0.6 * n})

    return build


SCALE_SIZES = (10, 50, 100, 200, 500)

REGISTRY: dict[str, Callable[[], ScenarioSpec]] = {
    "normal": build_normal,
    "crossing": build_crossing,
    "heavy_clutter": build_heavy_clutter,
    "dark_glider_conflict": build_dark_glider_conflict,
    "drone_incursion": build_drone_incursion,
    "adsb_spoof": build_adsb_spoof,
    "stress": build_stress,
    "swarm": build_swarm,
    "busy_terminal": build_busy_terminal,
    **{f"scale_{n}": build_scale(n) for n in SCALE_SIZES},
}


def build_scenario(name: str) -> ScenarioSpec:
    if name not in REGISTRY:
        raise KeyError(f"unknown scenario '{name}'")
    return REGISTRY[name]()


def scenario_catalog() -> list[dict[str, str]]:
    out = []
    for name, builder in REGISTRY.items():
        spec = builder()
        out.append({"name": name, "title": spec.title, "description": spec.description})
    return out
