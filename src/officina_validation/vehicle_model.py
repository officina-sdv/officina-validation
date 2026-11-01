# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Headless longitudinal vehicle model.

The vehicle follows the ACC acceleration request through a first-order lag
while the request is fresh and no cancel is latched. Otherwise the driveline is
open and the vehicle coasts down under rolling and aerodynamic resistance; the
last request is never held.
"""

from dataclasses import dataclass

KPH_PER_MPS = 3.6


@dataclass(frozen=True)
class ModelParams:
    #: A request older than this is ignored (the ADAS is considered silent).
    request_timeout_s: float = 0.1
    #: Time constant of the powertrain and brakes.
    lag_s: float = 0.3
    #: Physical limits of the vehicle.
    max_traction_mps2: float = 3.0
    max_braking_mps2: float = -8.0
    #: Coasting resistance: rolling + aero * v^2.
    rolling_mps2: float = 0.15
    aero_per_m: float = 0.0004
    #: Range of the radar.
    radar_range_m: float = 150.0


@dataclass
class LeadVehicle:
    gap_m: float
    speed_kph: float


class VehicleModel:
    def __init__(self, params: ModelParams, speed_kph: float, t0: float, lead: LeadVehicle | None = None):
        self.params = params
        self.speed_mps = max(speed_kph, 0.0) / KPH_PER_MPS
        self.position_m = 0.0
        self.acceleration_mps2 = 0.0
        self.collided = False
        self._t = t0
        self._request: float | None = None
        self._request_t: float | None = None
        self._cancel = False
        self._lead_position_m = lead.gap_m if lead else None
        self._lead_speed_mps = lead.speed_kph / KPH_PER_MPS if lead else 0.0

    @property
    def speed_kph(self) -> float:
        return self.speed_mps * KPH_PER_MPS

    @property
    def gap_m(self) -> float | None:
        if self._lead_position_m is None:
            return None
        return self._lead_position_m - self.position_m

    @property
    def lead_speed_kph(self) -> float | None:
        return None if self._lead_position_m is None else self._lead_speed_mps * KPH_PER_MPS

    @property
    def radar_distance_m(self) -> float:
        gap = self.gap_m
        if gap is None or gap < 0.0 or gap > self.params.radar_range_m:
            return -1.0
        return gap

    def set_request(self, acceleration_mps2: float, t: float) -> None:
        self._request = acceleration_mps2
        self._request_t = t

    def set_cancel(self, cancel: bool, t: float) -> None:
        del t  # the cancel acts at once; the time is accepted for symmetry with set_request
        self._cancel = cancel

    def request_age_s(self, t: float) -> float | None:
        return None if self._request_t is None else t - self._request_t

    def adas_in_control(self, t: float) -> bool:
        age = self.request_age_s(t)
        return not self._cancel and age is not None and age <= self.params.request_timeout_s

    def step(self, t: float) -> None:
        dt = t - self._t
        if dt <= 0.0:
            return
        self._t = t
        p = self.params
        if self.adas_in_control(t):
            target = min(max(self._request, p.max_braking_mps2), p.max_traction_mps2)
            self.acceleration_mps2 += (target - self.acceleration_mps2) * min(1.0, dt / p.lag_s)
        else:
            resistance = p.rolling_mps2 + p.aero_per_m * self.speed_mps**2 if self.speed_mps > 0.0 else 0.0
            self.acceleration_mps2 = -resistance
        self.speed_mps = max(0.0, self.speed_mps + self.acceleration_mps2 * dt)
        if self.speed_mps == 0.0 and self.acceleration_mps2 < 0.0:
            self.acceleration_mps2 = 0.0  # standing still
        self.position_m += self.speed_mps * dt
        if self._lead_position_m is not None:
            self._lead_position_m += self._lead_speed_mps * dt
            if self.gap_m <= 0.0:
                self.collided = True
