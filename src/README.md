<!--
SPDX-License-Identifier: Apache-2.0
SPDX-FileCopyrightText: 2026 The Officina SDV Authors
-->

# The harness as a Python package

`src/`

`src/officina_validation` is the whole harness: one Python 3.13 package, installed by `make setup`. Its only run-time dependency is `eclipse-zenoh`.

| Module | Does |
|---|---|
| `runner.py` | Command line (`list`, `run`); runs each scenario and writes the results folder |
| `scenarios.py` | The five scenarios and their checks |
| `simulation.py` | Steps the vehicle model at 50 Hz, publishes its signals, consumes the acceleration request and the cancel |
| `vehicle_model.py` | Longitudinal vehicle dynamics, optional lead vehicle, radar distance, collision detection |
| `bus.py` | Zenoh session for the X-COM bus; records every message sent and received |
| `acc_process.py` | Starts, stops and kills the two acc-demo processes |
| `evaluation.py` | Pure functions over recorded traces: reaction time, silence detection, settle time |
| `verdict.py` | Pass, fail and blocked verdicts, JUnit XML, sha256 manifests |
| `keys.py`, `payload.py` | X-COM key names and the text payload codec |

The unit tests of these modules are in [`../tests`](../tests/README.md). The scenarios, the results layout and all options are described in the [root README](../README.md).

## Use

From the repository root:

```bash
make setup
uv run python -I -m officina_validation list
uv run python -I -m officina_validation run --acc-demo ../acc-demo --scenario speed_signal_loss
```

`run` needs a built [acc-demo](https://github.com/officina-sdv/acc-demo) checkout. Without one, every scenario ends as blocked, with the reason.
