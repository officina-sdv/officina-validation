# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""X-COM bus access over Zenoh, with a time-stamped trace of every message."""

import csv
import threading
import time
from collections.abc import Callable
from pathlib import Path

import zenoh

from . import keys
from .payload import parse_bool, parse_number

Listener = Callable[[float, str, str], None]


class Trace:
    """Thread-safe record of bus traffic: (monotonic time, direction, key, payload)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: list[tuple[float, str, str, str]] = []

    def add(self, t: float, direction: str, key: str, payload: str) -> None:
        with self._lock:
            self._records.append((t, direction, key, payload))

    def records(self) -> list[tuple[float, str, str, str]]:
        with self._lock:
            return list(self._records)

    def times(self, key: str, direction: str = "rx", payload: str | None = None) -> list[float]:
        return [t for t, d, k, p in self.records() if k == key and d == direction and (payload is None or p == payload)]

    def numbers(self, key: str, direction: str = "rx") -> list[tuple[float, float]]:
        out = []
        for t, d, k, p in self.records():
            if k == key and d == direction:
                value = parse_number(p)
                if value is not None:
                    out.append((t, value))
        return out

    def booleans(self, key: str, direction: str = "rx") -> list[tuple[float, bool]]:
        out = []
        for t, d, k, p in self.records():
            if k == key and d == direction:
                value = parse_bool(p)
                if value is not None:
                    out.append((t, value))
        return out

    def write_csv(self, path: Path, t0: float) -> None:
        with path.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["t_s", "direction", "key", "payload"])
            for t, d, k, p in self.records():
                writer.writerow([f"{t - t0:.6f}", d, k, p])


class XcomBus:
    """A Zenoh session for the harness.

    By default the harness runs its own Zenoh router on `listen`, so nothing
    else is needed on the machine. With `connect`, it joins an existing router
    as a client instead.
    """

    def __init__(self, listen: str | None = "tcp/127.0.0.1:7447", connect: str | None = None) -> None:
        config = zenoh.Config()
        if connect:
            config.insert_json5("mode", '"client"')
            config.insert_json5("connect/endpoints", f'["{connect}"]')
        else:
            config.insert_json5("mode", '"router"')
            config.insert_json5("listen/endpoints", f'["{listen}"]')
        config.insert_json5("scouting/multicast/enabled", "false")
        self.endpoint = connect or listen
        self.trace = Trace()
        self._listeners: list[Listener] = []
        self._session = zenoh.open(config)
        self._subscriber = self._session.declare_subscriber("adas/cruise_control/**", self._on_sample)

    def _on_sample(self, sample: "zenoh.Sample") -> None:
        t = time.monotonic()
        key = str(sample.key_expr)
        payload = sample.payload.to_string()
        self.trace.add(t, "rx", key, payload)
        for listener in list(self._listeners):
            listener(t, key, payload)

    def add_listener(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def clear_listeners(self) -> None:
        self._listeners.clear()

    def publish(self, key: str, payload: str) -> float:
        t = time.monotonic()
        self._session.put(key, payload)
        self.trace.add(t, "tx", key, payload)
        return t

    def close(self) -> None:
        self._subscriber.undeclare()
        self._session.close()


__all__ = ["Trace", "XcomBus", "keys"]
