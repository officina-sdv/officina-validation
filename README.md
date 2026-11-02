<!--
SPDX-License-Identifier: Apache-2.0
SPDX-FileCopyrightText: 2026 The Officina SDV Authors
-->

# officina-validation

The end-to-end validation harness for [acc-demo](../acc-demo), an adaptive cruise control built on Eclipse S-CORE.

The harness plays the vehicle. It runs a headless longitudinal vehicle model on the X-COM bus (Zenoh), drives acc-demo through scenarios, and writes a verdict for each one. Each verdict comes with evidence that can be checked later.

## How it fits together

```mermaid
flowchart LR
    runner["runner.py<br/>scenarios, verdicts"]
    subgraph bus["X-COM bus (Zenoh router, tcp/127.0.0.1:7447)"]
    end
    model["vehicle model<br/>50 Hz: clock, speed,<br/>radar distance, engaged"]
    acc["acc-demo<br/>acc_gateway + acc_controller"]
    out[("results/<br/>verdict.json, junit.xml,<br/>traces, manifest.sha256")]

    runner --> model
    runner -->|starts, stops| acc
    model <-->|inputs / acceleration request, cancel| bus
    acc <--> bus
    runner --> out
```

## What is in it

| Part | Module | Does |
|---|---|---|
| Vehicle model | `vehicle_model.py` | Longitudinal dynamics: follows the acceleration request through a 0.3 s lag while the request is fresh (at most 100 ms old) and no cancel is latched. Otherwise it coasts down under rolling and aerodynamic resistance and never holds the last request. Optional lead vehicle at constant speed; radar range 150 m; collision detection. |
| Bus | `bus.py` | Opens Zenoh. By default the harness runs its own router on `tcp/127.0.0.1:7447`. Records every message sent and received with a monotonic time stamp. |
| Simulation | `simulation.py` | Steps the model at 50 Hz and publishes the vehicle clock, speed, radar distance and cruise control engaged status. Consumes the acceleration request and the cancel. Flags a silent ADAS when no acceleration request arrives within 100 ms. Inputs can be dropped to inject faults. |
| Scenarios | `scenarios.py` | The five scenarios below |
| Verdicts and evidence | `verdict.py`, `evaluation.py` | Pass, fail or blocked from named checks; JUnit XML; sha256 manifests |
| Runner | `runner.py` | Command line; starts acc-demo for each scenario and writes the results |

## Scenarios

| Scenario | Proves | Main checks |
|---|---|---|
| `nominal_cruise` | Reaches and holds the set speed | Engage at 70 km/h, +10 km/h. Settles within ±1.5 km/h of 80 km/h within 12 s, holds within ±1 km/h, overshoot at most 2 km/h, no cancel |
| `lead_vehicle_approach` | Brakes to keep the gap | 80 km/h towards a vehicle 80 m ahead at 50 km/h. No collision; braking while below the set speed; time gap never below 1.0 s; ends at the lead speed ±3 km/h with a time gap of 1.3 to 2.3 s |
| `speed_signal_loss` | Cancels within the budget | While accelerating, the speed signal stops. Cancel within 50 ms of the last speed sample; every acceleration request after the cancel is exactly 0; the vehicle coasts |
| `adas_silent` | The vehicle model coasts down, and the harness detects a silent ADAS | Both acc-demo processes are killed at once. The harness flags the silence within 150 ms of the last output; the model coasts and does not hold the last request |
| `reaction_timing` | Measures the reaction time against the 50 ms budget | Each periodic input (clock, speed, radar distance, engaged status) is dropped 3 times. Every trial must cancel; the maximum must stay within 50 ms. Reports minimum, mean, maximum and per-input maximum |

Every scenario that drives the ACC also checks that all acceleration requests stay within [−3, +2] m/s².

The reaction time is measured from the last sample of the lost input that the harness put on the bus to the first `cancel_req = true` that the harness received. Both times come from the same monotonic clock.

In these scenarios the harness also plays the driver and the vehicle control unit. It publishes `vcu/control/cc_engage_sts = true` all the time, and it presses the engage and set speed buttons as short pulses on `cc_engage_req` and `delta_speed`.

A scenario is **blocked**, with the reason, when it cannot run: acc-demo is missing or not built, the bus cannot be opened, or acc-demo does not come up.

## Results

```
results/<UTC time>/
    summary.json          verdicts, harness and acc-demo revisions, environment
    junit.xml             one test case per scenario (blocked = skipped)
    manifest.sha256       sha256 of every file of the run
    <scenario>/
        verdict.json      verdict, reason, checks and metrics
        junit.xml
        bus_trace.csv     every X-COM message sent and received
        vehicle_trace.csv speed, gap, acceleration, control state of the model
        acc_gateway.log
        acc_controller.log
        manifest.sha256   sha256 of every file of the scenario
```

The manifests use the `sha256sum` format:

```bash
cd results/<UTC time> && sha256sum -c manifest.sha256
```

## Set up

Prerequisites: [uv](https://docs.astral.sh/uv/) and GNU make. uv provides Python 3.13 and installs the locked dependencies (`eclipse-zenoh` 1.10.1, `pytest`). `uv.lock` pins every artefact by hash.

```bash
make setup
```

Without uv, `requirements.txt` holds the same pins with hashes:

```bash
python3.13 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install --no-deps -e .
```

## Test

```bash
make test
```

The unit tests cover the vehicle model, the verdict rules, the JUnit and manifest output, the payload codec and the trace evaluation used by the checks.

## Run

Build acc-demo first (see its README), then run the scenarios against it:

```bash
make acc-demo ACC_DEMO=../acc-demo     # bazelisk build //src/... in the acc-demo checkout
make scenarios ACC_DEMO=../acc-demo
```

The command line offers more options:

```bash
uv run python -I -m officina_validation list
uv run python -I -m officina_validation run --acc-demo ../acc-demo --scenario speed_signal_loss
uv run python -I -m officina_validation run --connect tcp/127.0.0.1:7447   # use an existing Zenoh router
```

Exit status: 0 when every scenario passes, 1 when any fails, 2 when none fails but some are blocked.

The scenarios run in real time, about 75 s in total. Port 7447 must be free unless `--connect` is used.

## Stages with Officina SDV

The harness grows with Officina SDV. Each stage runs the same scenarios in a more complete setting.

| Stage | Where the scenarios run |
|---|---|
| 0 (now) | On a workstation, against a locally built acc-demo |
| 1 | As workflows on an Officina SDV lab, with images from the lab's registry and results in its object store |
| 2 | Started by a pull request on acc-demo, reported back as a check |
| 3 | With remote-cached builds and signed images |
| 4 | Against the hosted X-Verse virtual vehicle, as required checks; a change that removes the freshness watchdog turns the check red |
| 5 | With traceable evidence from requirement to test to result, signed delivery and dashboards per run |

A simulator that drives acc-demo must publish its inputs at 50 Hz or faster (see the acc-demo README).

## License

Apache License 2.0. See [LICENSE](LICENSE).
