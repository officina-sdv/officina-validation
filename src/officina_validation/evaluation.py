# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Pure functions that evaluate recorded traces. Times are in seconds."""

import bisect
from collections.abc import Sequence

Samples = Sequence[tuple[float, float]]


def first_at_or_after(times: Sequence[float], t0: float) -> float | None:
    """First time in a sorted sequence that is >= t0."""
    index = bisect.bisect_left(times, t0)
    return times[index] if index < len(times) else None


def reaction_time_s(last_sample_t: float, cancel_times: Sequence[float]) -> float | None:
    """Time from the last sample of a lost input to the first cancel after it."""
    first = first_at_or_after(cancel_times, last_sample_t)
    return None if first is None else first - last_sample_t


def silence_detected_at(output_times: Sequence[float], timeout_s: float, t_end: float,
                        t_start: float | None = None) -> float | None:
    """When a monitor with the given timeout first sees no output.

    Looks for the first gap longer than the timeout between consecutive
    outputs (starting at t_start when given) or after the last output.
    """
    previous = t_start if t_start is not None else (output_times[0] if output_times else None)
    if previous is None:
        return None
    for t in output_times:
        if t < previous:
            continue
        if t - previous > timeout_s:
            return previous + timeout_s
        previous = t
    if t_end - previous > timeout_s:
        return previous + timeout_s
    return None


def settle_time_s(samples: Samples, target: float, tolerance: float, t_from: float) -> float | None:
    """Time of the last entry into the band target +/- tolerance, if it stays there to the end."""
    settled: float | None = None
    for t, value in samples:
        if t < t_from:
            continue
        inside = abs(value - target) <= tolerance
        if inside and settled is None:
            settled = t
        elif not inside:
            settled = None
    return settled


def holds_within(samples: Samples, target: float, tolerance: float, t_from: float, t_to: float) -> bool:
    """True when there are samples in [t_from, t_to] and all are within the band."""
    window = [value for t, value in samples if t_from <= t <= t_to]
    return bool(window) and all(abs(value - target) <= tolerance for value in window)


def values_after(samples: Samples, t0: float) -> list[float]:
    return [value for t, value in samples if t >= t0]


def time_gap_s(gap_m: float, speed_mps: float) -> float:
    return float("inf") if speed_mps <= 0.0 else gap_m / speed_mps
