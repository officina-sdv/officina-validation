# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""The stage-0 scenarios. Each one returns a ScenarioResult with named checks."""

import signal
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import keys
from .acc_process import AccDemo
from .bus import XcomBus
from .evaluation import holds_within, reaction_time_s, settle_time_s, silence_detected_at, time_gap_s, values_after
from .simulation import Simulation
from .vehicle_model import KPH_PER_MPS, LeadVehicle, ModelParams, VehicleModel
from .verdict import Check, ScenarioResult

#: Longest allowed time from the last sample of a lost input to the cancel on the bus.
REACTION_BUDGET_S = 0.050
#: Longest allowed time for the harness to flag a silent ADAS after its last output.
SILENCE_DETECTION_BUDGET_S = 0.150
READY_TIMEOUT_S = 15.0


class Blocked(Exception):
    """The scenario cannot run; the message is the reason."""


@dataclass
class Context:
    bus: XcomBus
    acc: AccDemo
    sim: Simulation
    out_dir: Path

    @property
    def trace(self):
        return self.bus.trace

    def wait_ready(self) -> None:
        """Waits until acc-demo publishes its first acceleration request."""
        deadline = time.monotonic() + READY_TIMEOUT_S
        while time.monotonic() < deadline:
            if self.trace.times(keys.ACCELERATION_REQUEST):
                return
            if not all(self.acc.alive().values()):
                raise Blocked(f"acc-demo exited during start-up: {self.acc.alive()} (see the logs in {self.out_dir})")
            time.sleep(0.05)
        raise Blocked(f"acc-demo did not publish on the bus within {READY_TIMEOUT_S:.0f} s")

    def engage(self) -> float:
        return self.sim.pulse(keys.ENGAGE_REQUEST, "true", "false")

    def change_set_speed(self, delta_kph: float) -> float:
        return self.sim.pulse(keys.DELTA_SPEED, f"{delta_kph:.1f}", "0.0")

    def engaged_without_cancel(self, since: float, settle_s: float = 0.2) -> bool:
        """After an engage request at \`since\`: True when no cancel is latched any more.

        A latched cancel is repeated on the bus every output period, so the
        absence of "true" over the settle window means the cancel is clear.
        """
        time.sleep(max(0.0, since + settle_s - time.monotonic()))
        recent = [t for t in self.trace.times(keys.CANCEL_REQUEST, payload="true") if t >= since + settle_s / 2]
        return not recent


def _acceleration_range_check(ctx: Context) -> Check:
    low, high = keys.ACCELERATION_LIMITS_MPS2
    values = [v for _, v in ctx.trace.numbers(keys.ACCELERATION_REQUEST)]
    bad = [v for v in values if not low <= v <= high]
    return Check("acceleration_in_range", bool(values) and not bad,
                 f"{len(values)} requests, {len(bad)} outside [{low}, {high}] m/s^2")


def _no_cancel_check(ctx: Context, since: float) -> Check:
    cancels = [t for t, v in ctx.trace.booleans(keys.CANCEL_REQUEST) if v and t >= since]
    return Check("no_cancel", not cancels, f"{len(cancels)} cancel messages")


def nominal_cruise(ctx: Context) -> ScenarioResult:
    """Engage at 70 km/h, raise the set speed to 80 km/h; reach and hold it."""
    target = 80.0
    ctx.wait_ready()
    time.sleep(0.5)
    t_engage = ctx.engage()
    time.sleep(0.5)
    t_delta = ctx.change_set_speed(10.0)
    time.sleep(15.0)
    t_end = time.monotonic()

    speeds = ctx.sim.state_series(1)
    targets = ctx.trace.numbers(keys.TARGET_SPEED)
    settle = settle_time_s(speeds, target, 1.5, t_delta)
    final_target = targets[-1][1] if targets else None
    window = [v for t, v in speeds if t >= t_delta]
    metrics = {
        "set_speed_kph": final_target,
        "settle_time_s": None if settle is None else round(settle - t_delta, 3),
        "max_speed_kph": round(max(window), 3) if window else None,
        "final_speed_kph": round(speeds[-1][1], 3) if speeds else None,
    }
    checks = [
        Check("set_speed_reported", final_target is not None and abs(final_target - target) < 0.01,
              f"target speed on the bus: {final_target} km/h"),
        Check("reaches_set_speed", settle is not None and settle - t_delta <= 12.0,
              f"settled within 1.5 km/h after {metrics['settle_time_s']} s (limit 12 s)"),
        Check("holds_set_speed", holds_within(speeds, target, 1.0, t_end - 3.0, t_end),
              "within 1.0 km/h over the last 3 s"),
        Check("no_overshoot", metrics["max_speed_kph"] is not None and metrics["max_speed_kph"] <= target + 2.0,
              f"maximum {metrics['max_speed_kph']} km/h (limit {target + 2.0})"),
        _no_cancel_check(ctx, t_engage),
        _acceleration_range_check(ctx),
    ]
    return ScenarioResult.from_checks("nominal_cruise", checks, metrics, 0.0)


def lead_vehicle_approach(ctx: Context) -> ScenarioResult:
    """Cruise at 80 km/h towards a slower lead vehicle (50 km/h, 80 m ahead); keep the gap."""
    set_speed, lead_speed = 80.0, 50.0
    ctx.wait_ready()
    time.sleep(0.5)
    t_engage = ctx.engage()
    time.sleep(35.0)

    states = [s for s in ctx.sim.states if s[0] >= t_engage]
    gaps = [(t, gap) for t, _, gap, _, _ in states if gap >= 0.0]
    time_gaps = [(t, time_gap_s(gap, speed / KPH_PER_MPS)) for t, speed, gap, _, _ in states]
    requests = ctx.trace.numbers(keys.ACCELERATION_REQUEST)
    speeds = ctx.sim.state_series(1)

    def speed_at(t: float) -> float:
        earlier = [v for ts, v in speeds if ts <= t]
        return earlier[-1] if earlier else speeds[0][1]

    braking_below_set = [(t, a) for t, a in requests if t >= t_engage and a < 0.0 and speed_at(t) < set_speed]
    final_t, final_speed, final_gap, _, _ = states[-1]
    final_time_gap = time_gap_s(final_gap, final_speed / KPH_PER_MPS)
    min_time_gap = min(tg for _, tg in time_gaps)
    metrics = {
        "min_gap_m": round(min(g for _, g in gaps), 3) if gaps else None,
        "min_time_gap_s": round(min_time_gap, 3),
        "final_gap_m": round(final_gap, 3),
        "final_time_gap_s": round(final_time_gap, 3),
        "final_speed_kph": round(final_speed, 3),
        "min_acceleration_request_mps2": round(min((a for _, a in requests), default=0.0), 3),
    }
    checks = [
        Check("no_collision", not ctx.sim.model.collided, f"minimum gap {metrics['min_gap_m']} m"),
        Check("brakes_below_set_speed", bool(braking_below_set),
              f"{len(braking_below_set)} braking requests while below the set speed"),
        Check("keeps_time_gap", min_time_gap >= 1.0, f"minimum time gap {metrics['min_time_gap_s']} s (limit 1.0 s)"),
        Check("follows_lead_speed", abs(final_speed - lead_speed) <= 3.0,
              f"final speed {metrics['final_speed_kph']} km/h (lead {lead_speed} km/h, tolerance 3)"),
        Check("settles_at_time_gap", 1.3 <= final_time_gap <= 2.3,
              f"final time gap {metrics['final_time_gap_s']} s (expected 1.3 to 2.3 s)"),
        _no_cancel_check(ctx, t_engage),
        _acceleration_range_check(ctx),
    ]
    return ScenarioResult.from_checks("lead_vehicle_approach", checks, metrics, 0.0)


def speed_signal_loss(ctx: Context) -> ScenarioResult:
    """While accelerating, the vehicle speed signal stops: cancel within 50 ms, zero acceleration."""
    ctx.wait_ready()
    time.sleep(0.5)
    ctx.engage()
    time.sleep(0.3)
    ctx.change_set_speed(10.0)
    time.sleep(2.0)
    t_drop = time.monotonic()
    ctx.sim.dropped.add(keys.VELOCITY_STATUS)
    time.sleep(2.0)
    t_end = time.monotonic()

    sent = [t for t in ctx.trace.times(keys.VELOCITY_STATUS, "tx") if t <= t_drop + 0.001]
    last_sample = sent[-1]
    cancels = ctx.trace.times(keys.CANCEL_REQUEST, payload="true")
    reaction = reaction_time_s(last_sample, cancels)
    first_cancel = last_sample + reaction if reaction is not None else None
    before = [a for t, a in ctx.trace.numbers(keys.ACCELERATION_REQUEST) if t < last_sample]
    after = []
    if first_cancel is not None:
        for key in (keys.ACCELERATION_REQUEST, keys.ACCELERATION_REQUEST_COMPAT):
            after += values_after(ctx.trace.numbers(key), first_cancel)
    speeds = ctx.sim.state_series(1)
    speed_at_cancel = next((v for t, v in speeds if first_cancel is not None and t >= first_cancel), None)
    _, speed_end, _, _, in_control_end = ctx.sim.last_state()
    metrics = {
        "reaction_ms": None if reaction is None else round(reaction * 1000.0, 2),
        "budget_ms": REACTION_BUDGET_S * 1000.0,
        "acceleration_before_loss_mps2": round(before[-1], 3) if before else None,
        "speed_at_cancel_kph": None if speed_at_cancel is None else round(speed_at_cancel, 3),
        "speed_end_kph": round(speed_end, 3),
    }
    checks = [
        Check("was_accelerating", bool(before) and before[-1] > 0.0,
              f"last request before the loss {metrics['acceleration_before_loss_mps2']} m/s^2"),
        Check("cancel_within_budget", reaction is not None and reaction <= REACTION_BUDGET_S,
              f"cancel {metrics['reaction_ms']} ms after the last speed sample (budget 50 ms)"),
        Check("zero_acceleration_after_cancel", bool(after) and all(a == 0.0 for a in after),
              f"{len(after)} requests after the cancel, non-zero: {sum(a != 0.0 for a in after)}"),
        Check("vehicle_coasts", speed_at_cancel is not None and speed_end < speed_at_cancel and not in_control_end,
              f"speed {metrics['speed_at_cancel_kph']} -> {metrics['speed_end_kph']} km/h"),
        _acceleration_range_check(ctx),
    ]
    del t_end
    return ScenarioResult.from_checks("speed_signal_loss", checks, metrics, 0.0)


def adas_silent(ctx: Context) -> ScenarioResult:
    """The whole ACC stops at once (both processes killed): the model coasts, the harness flags it."""
    ctx.wait_ready()
    time.sleep(0.5)
    ctx.engage()
    time.sleep(0.3)
    ctx.change_set_speed(10.0)
    time.sleep(2.0)
    t_kill = time.monotonic()
    speed_at_kill = ctx.sim.last_state()[1]
    ctx.acc.kill(signal.SIGKILL)
    time.sleep(3.0)
    t_end = time.monotonic()

    outputs = ctx.trace.times(keys.ACCELERATION_REQUEST)
    last_output = max((t for t in outputs if t <= t_kill + 0.5), default=None)
    detected = next((t for t in ctx.sim.silence_events if t >= t_kill - 0.5), None)
    offline = silence_detected_at(outputs, ctx.sim.model.params.request_timeout_s, t_end, t_start=t_kill - 1.0)
    detection = None if detected is None or last_output is None else detected - last_output
    _, speed_end, _, accel_end, in_control_end = ctx.sim.last_state()
    metrics = {
        "detection_ms": None if detection is None else round(detection * 1000.0, 2),
        "detection_budget_ms": SILENCE_DETECTION_BUDGET_S * 1000.0,
        "speed_at_kill_kph": round(speed_at_kill, 3),
        "speed_end_kph": round(speed_end, 3),
        "acceleration_end_mps2": round(accel_end, 3),
        "outputs_after_kill": sum(t > t_kill + 0.05 for t in outputs),
    }
    checks = [
        Check("adas_was_in_control", any(s[4] for s in ctx.sim.states if s[0] < t_kill), "before the stop"),
        Check("silence_detected", detection is not None and detection <= SILENCE_DETECTION_BUDGET_S,
              f"flagged {metrics['detection_ms']} ms after the last ACC output (budget 150 ms)"),
        Check("silence_confirmed_offline", offline is not None, "trace evaluation agrees"),
        Check("vehicle_coasts", speed_end < speed_at_kill - 1.0 and accel_end < 0.0 and not in_control_end,
              f"speed {metrics['speed_at_kill_kph']} -> {metrics['speed_end_kph']} km/h, "
              f"acceleration {metrics['acceleration_end_mps2']} m/s^2"),
    ]
    return ScenarioResult.from_checks("adas_silent", checks, metrics, 0.0)


def reaction_timing(ctx: Context, trials_per_input: int = 3) -> ScenarioResult:
    """Drops each periodic input in turn and measures the time to the cancel on the bus."""
    ctx.wait_ready()
    time.sleep(0.5)
    trials = []
    for repetition in range(trials_per_input):
        for key in keys.PERIODIC_INPUTS:
            t_engage = ctx.engage()
            if not ctx.engaged_without_cancel(t_engage):
                trials.append({"input": key, "repetition": repetition, "reaction_ms": None,
                               "note": "could not engage"})
                continue
            time.sleep(0.3)
            t_drop = time.monotonic()
            ctx.sim.dropped.add(key)
            time.sleep(0.3)
            ctx.sim.dropped.discard(key)
            sent = [t for t in ctx.trace.times(key, "tx") if t <= t_drop + 0.001]
            reaction = reaction_time_s(sent[-1], ctx.trace.times(keys.CANCEL_REQUEST, payload="true"))
            trials.append({"input": key, "repetition": repetition,
                           "reaction_ms": None if reaction is None else round(reaction * 1000.0, 2)})
            time.sleep(0.2)
    measured = [t["reaction_ms"] for t in trials if t["reaction_ms"] is not None]
    per_input = {key: max((t["reaction_ms"] for t in trials if t["input"] == key and t["reaction_ms"] is not None),
                          default=None) for key in keys.PERIODIC_INPUTS}
    metrics = {
        "trials": trials,
        "count": len(trials),
        "max_ms": max(measured) if measured else None,
        "mean_ms": round(statistics.mean(measured), 2) if measured else None,
        "min_ms": min(measured) if measured else None,
        "max_ms_per_input": per_input,
        "budget_ms": REACTION_BUDGET_S * 1000.0,
    }
    checks = [
        Check("every_trial_cancelled", len(measured) == len(trials) and bool(trials),
              f"{len(measured)} of {len(trials)} trials produced a cancel"),
        Check("within_budget", bool(measured) and max(measured) <= REACTION_BUDGET_S * 1000.0,
              f"maximum {metrics['max_ms']} ms, mean {metrics['mean_ms']} ms (budget 50 ms)"),
    ]
    return ScenarioResult.from_checks("reaction_timing", checks, metrics, 0.0)


@dataclass(frozen=True)
class Scenario:
    name: str
    run: Callable[[Context], ScenarioResult]
    speed_kph: float
    lead: LeadVehicle | None = None

    @property
    def description(self) -> str:
        return (self.run.__doc__ or "").strip().splitlines()[0]


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in (
        Scenario("nominal_cruise", nominal_cruise, 70.0),
        Scenario("lead_vehicle_approach", lead_vehicle_approach, 80.0, LeadVehicle(gap_m=80.0, speed_kph=50.0)),
        Scenario("speed_signal_loss", speed_signal_loss, 70.0),
        Scenario("adas_silent", adas_silent, 80.0),
        Scenario("reaction_timing", reaction_timing, 70.0),
    )
}


def make_model(scenario: Scenario, t0: float) -> VehicleModel:
    return VehicleModel(ModelParams(), scenario.speed_kph, t0, scenario.lead)
