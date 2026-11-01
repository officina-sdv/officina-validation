# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Real-time loop: steps the vehicle model and publishes it on the X-COM bus."""

import threading
import time

from . import keys
from .bus import XcomBus
from .payload import format_bool, format_number, parse_bool, parse_number
from .vehicle_model import VehicleModel


class Simulation:
    """Runs the vehicle model at a fixed period and plays the vehicle side of the bus.

    The simulation publishes the vehicle clock, speed, radar distance and the
    cruise control engaged status, consumes the acceleration request and the
    cancel, and watches for a silent ADAS (no acceleration request within the
    model's request timeout).
    """

    def __init__(self, bus: XcomBus, model: VehicleModel, period_s: float = 0.02) -> None:
        self.bus = bus
        self.model = model
        self.period_s = period_s
        self.dropped: set[str] = set()
        self.engage_status = True
        #: (t, speed_kph, gap_m or -1, acceleration_mps2, adas_in_control)
        self.states: list[tuple[float, float, float, float, bool]] = []
        #: Times when the harness detected a silent ADAS.
        self.silence_events: list[float] = []
        self.t0 = time.monotonic()
        self._lock = threading.Lock()
        self._last_request_t: float | None = None
        self._silent = False
        self._running = False
        self._thread: threading.Thread | None = None
        bus.add_listener(self._on_output)

    def _on_output(self, t: float, key: str, payload: str) -> None:
        with self._lock:
            if key == keys.ACCELERATION_REQUEST:
                value = parse_number(payload)
                if value is not None:
                    self.model.set_request(value, t)
                    self._last_request_t = t
                    self._silent = False
            elif key == keys.CANCEL_REQUEST:
                value = parse_bool(payload)
                if value is not None:
                    self.model.set_cancel(value, t)

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="vehicle-model", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join()
        self.bus.clear_listeners()

    def _publish(self, key: str, payload: str) -> None:
        if key not in self.dropped:
            self.bus.publish(key, payload)

    def _loop(self) -> None:
        next_tick = time.monotonic()
        timeout = self.model.params.request_timeout_s
        while self._running:
            t = time.monotonic()
            with self._lock:
                self.model.step(t)
                speed = self.model.speed_kph
                distance = self.model.radar_distance_m
                gap = self.model.gap_m
                self.states.append((t, speed, -1.0 if gap is None else gap, self.model.acceleration_mps2,
                                    self.model.adas_in_control(t)))
                if (self._last_request_t is not None and not self._silent
                        and t - self._last_request_t > timeout):
                    self._silent = True
                    self.silence_events.append(t)
            self._publish(keys.CLOCK_STATUS, format_number(t - self.t0))
            self._publish(keys.VELOCITY_STATUS, format_number(speed))
            self._publish(keys.OBSTACLE_DISTANCE, format_number(distance))
            self._publish(keys.ENGAGE_STATUS, format_bool(self.engage_status))
            next_tick += self.period_s
            delay = next_tick - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.monotonic()

    def pulse(self, key: str, on: str, off: str, width_s: float = 0.1) -> float:
        """Publishes on, then off after width_s (a button press). Returns the press time."""
        t = self.bus.publish(key, on)
        time.sleep(width_s)
        self.bus.publish(key, off)
        return t

    def state_series(self, index: int) -> list[tuple[float, float]]:
        with self._lock:
            return [(s[0], s[index]) for s in self.states]

    def last_state(self) -> tuple[float, float, float, float, bool]:
        with self._lock:
            return self.states[-1]

    def write_csv(self, path) -> None:
        with self._lock, open(path, "w") as handle:
            handle.write("t_s,speed_kph,gap_m,acceleration_mps2,adas_in_control\n")
            for t, speed, gap, accel, control in self.states:
                handle.write(f"{t - self.t0:.6f},{speed:.4f},{gap:.4f},{accel:.4f},{int(control)}\n")
