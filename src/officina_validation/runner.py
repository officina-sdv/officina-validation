# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Command line: runs scenarios against acc-demo and writes the evidence.

Layout of a run directory:

    <results>/<UTC time>/
        summary.json        verdict of every scenario and the run environment
        junit.xml           one test case per scenario
        manifest.sha256     sha256 of every file of the run
        <scenario>/
            verdict.json    pass, fail or blocked, with checks and metrics
            junit.xml       the scenario as a JUnit test case
            bus_trace.csv   every X-COM message sent and received
            vehicle_trace.csv  speed, gap, acceleration of the model
            acc_gateway.log, acc_controller.log
            manifest.sha256 sha256 of every file of the scenario
"""

import argparse
import datetime as dt
import json
import platform
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from . import __version__
from .acc_process import AccDemo
from .bus import XcomBus
from .scenarios import SCENARIOS, Blocked, Context, make_model
from .simulation import Simulation
from .verdict import ScenarioResult, Verdict, write_junit, write_manifest, write_verdict


def _git_revision(path: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                             check=True, timeout=10)
        dirty = subprocess.run(["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True, timeout=10).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return None


def _finish(result: ScenarioResult, scenario_dir: Path) -> ScenarioResult:
    write_verdict(result, scenario_dir / "verdict.json")
    write_junit([result], scenario_dir / "junit.xml")
    write_manifest(scenario_dir)
    return result


def run_scenario(name: str, bus: XcomBus | None, acc_root: Path, scenario_dir: Path,
                 blocked_reason: str | None) -> ScenarioResult:
    scenario_dir.mkdir(parents=True, exist_ok=True)
    if blocked_reason is not None:
        return _finish(ScenarioResult.blocked(name, blocked_reason), scenario_dir)

    scenario = SCENARIOS[name]
    bus.trace = type(bus.trace)()
    start = time.monotonic()
    sim = Simulation(bus, make_model(scenario, start))
    acc = AccDemo(acc_root, scenario_dir, bus.endpoint)
    sim.start()
    acc.start()
    try:
        result = scenario.run(Context(bus, acc, sim, scenario_dir))
    except Blocked as reason:
        result = ScenarioResult.blocked(name, str(reason))
    finally:
        acc.stop()
        sim.stop()
    result.duration_s = time.monotonic() - start
    bus.trace.write_csv(scenario_dir / "bus_trace.csv", sim.t0)
    sim.write_csv(scenario_dir / "vehicle_trace.csv")
    return _finish(result, scenario_dir)


def run(args: argparse.Namespace) -> int:
    names = args.scenario or list(SCENARIOS)
    unknown = [n for n in names if n not in SCENARIOS]
    if unknown:
        print(f"unknown scenario(s): {', '.join(unknown)}", file=sys.stderr)
        return 64
    acc_root = Path(args.acc_demo).resolve()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = Path(args.results) / stamp
    run_dir.mkdir(parents=True, exist_ok=False)

    blocked_reason = AccDemo.problem(acc_root)
    bus = None
    if blocked_reason is None:
        try:
            bus = XcomBus(listen=None if args.connect else args.listen, connect=args.connect)
        except Exception as error:  # noqa: BLE001 - any failure to open the bus blocks the run
            blocked_reason = f"cannot open the X-COM bus ({args.connect or args.listen}): {error}"

    results = []
    try:
        for name in names:
            print(f"--- {name}", flush=True)
            result = run_scenario(name, bus, acc_root, run_dir / name, blocked_reason)
            print(f"    {result.verdict.value.upper()}: {result.reason}", flush=True)
            results.append(result)
    finally:
        if bus is not None:
            bus.close()

    summary = {
        "harness": {"name": "officina-validation", "version": __version__,
                    "revision": _git_revision(Path(__file__).resolve().parent)},
        "system_under_test": {"name": "acc-demo", "path": str(acc_root), "revision": _git_revision(acc_root)},
        "environment": {"python": platform.python_version(), "zenoh": metadata.version("eclipse-zenoh"),
                        "platform": platform.platform()},
        "started_utc": stamp,
        "results": [r.to_dict() for r in results],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_junit(results, run_dir / "junit.xml")
    write_manifest(run_dir)
    print(f"results: {run_dir}")

    if any(r.verdict is Verdict.FAIL for r in results):
        return 1
    if any(r.verdict is Verdict.BLOCKED for r in results):
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="officina-validation", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list the scenarios")
    run_parser = sub.add_parser("run", help="run scenarios against acc-demo")
    run_parser.add_argument("--scenario", action="append", help="scenario to run (repeatable; default: all)")
    run_parser.add_argument("--acc-demo", default="../acc-demo", help="path to a built acc-demo checkout")
    run_parser.add_argument("--results", default="results", help="directory for the run results")
    run_parser.add_argument("--listen", default="tcp/127.0.0.1:7447", help="endpoint of the harness Zenoh router")
    run_parser.add_argument("--connect", help="join an existing Zenoh router instead of running one")
    args = parser.parse_args(argv)
    if args.command == "list":
        for scenario in SCENARIOS.values():
            print(f"{scenario.name:24s} {scenario.description}")
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
