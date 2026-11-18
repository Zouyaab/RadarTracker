"""Truth motion models.

State s = [x, y, vx, vy]: x east, y north (m), velocity in m/s.
Heading is measured clockwise from north, so heading h gives v = speed * (sin h, cos h).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def wrap_pi(a: float) -> float:
    """Wrap an angle to [-pi, pi)."""
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def heading_rad(vx: float, vy: float) -> float:
    """Heading clockwise from north in radians."""
    return math.atan2(vx, vy)


def velocity(speed: float, heading_deg: float) -> tuple[float, float]:
    """Velocity vector for a speed and heading in degrees clockwise from north."""
    h = math.radians(heading_deg)
    return speed * math.sin(h), speed * math.cos(h)


class MotionModel:
    """Advances a truth state by dt seconds."""

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        raise NotImplementedError


@dataclass
class ConstantVelocity(MotionModel):
    """p(t+dt) = p + v dt, v constant."""

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        out = s.copy()
        out[:2] += s[2:] * dt
        return out


@dataclass
class CoordinatedTurn(MotionModel):
    """Constant speed, constant turn rate omega (rad/s, positive = right turn)."""

    omega: float

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        h = heading_rad(s[2], s[3]) + self.omega * dt
        v = math.hypot(s[2], s[3])
        vx, vy = v * math.sin(h), v * math.cos(h)
        return np.array([s[0] + vx * dt, s[1] + vy * dt, vx, vy])


@dataclass
class WaypointCircuit(MotionModel):
    """Fly towards waypoints in turn at constant speed with a turn-rate limit."""

    waypoints: list[tuple[float, float]]
    speed: float
    max_turn_rate: float = math.radians(4.0)
    capture_m: float = 350.0
    loop: bool = True
    index: int = 0

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        n = len(self.waypoints)
        if self.index < n:
            wx, wy = self.waypoints[self.index]
            if math.hypot(wx - s[0], wy - s[1]) < self.capture_m:
                self.index += 1
                if self.loop:
                    self.index %= n
        h = heading_rad(s[2], s[3])
        if self.index < n:
            wx, wy = self.waypoints[self.index]
            desired = math.atan2(wx - s[0], wy - s[1])
            limit = self.max_turn_rate * dt
            h += max(-limit, min(limit, wrap_pi(desired - h)))
        vx, vy = self.speed * math.sin(h), self.speed * math.cos(h)
        return np.array([s[0] + vx * dt, s[1] + vy * dt, vx, vy])


@dataclass
class ErraticWalk(MotionModel):
    """Random heading walk (drone, bird flock) kept inside a home circle.

    Heading does a Brownian walk with sigma turn_sigma rad/sqrt(s); speed is an
    Ornstein-Uhlenbeck process around the nominal speed.
    """

    speed: float
    center: tuple[float, float]
    radius: float
    turn_sigma: float = 0.35
    speed_tau: float = 6.0
    speed_sigma: float = 0.25
    current_speed: float | None = field(default=None)

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        if self.current_speed is None:
            self.current_speed = max(math.hypot(s[2], s[3]), 0.1)
        h = heading_rad(s[2], s[3]) + self.turn_sigma * math.sqrt(dt) * rng.normal()
        dx, dy = self.center[0] - s[0], self.center[1] - s[1]
        if math.hypot(dx, dy) > self.radius:
            desired = math.atan2(dx, dy)
            limit = 0.6 * dt
            h += max(-limit, min(limit, wrap_pi(desired - h)))
        sp = self.current_speed
        sp += (self.speed - sp) / self.speed_tau * dt + self.speed_sigma * self.speed * math.sqrt(dt) * rng.normal()
        sp = max(0.2 * self.speed, min(1.8 * self.speed, sp))
        self.current_speed = sp
        vx, vy = sp * math.sin(h), sp * math.cos(h)
        return np.array([s[0] + vx * dt, s[1] + vy * dt, vx, vy])


@dataclass
class Hover(MotionModel):
    """Station keeping: velocity is an OU process around zero, pulled back to center."""

    center: tuple[float, float]
    sigma: float = 0.6
    k: float = 0.05

    def step(self, s: np.ndarray, dt: float, rng: np.random.Generator) -> np.ndarray:
        v = s[2:] + (-self.k * (s[:2] - np.array(self.center)) - 0.5 * s[2:]) * dt
        v = v + self.sigma * math.sqrt(dt) * rng.normal(size=2)
        return np.array([s[0] + v[0] * dt, s[1] + v[1] * dt, v[0], v[1]])
