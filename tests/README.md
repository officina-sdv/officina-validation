<!--
SPDX-License-Identifier: Apache-2.0
SPDX-FileCopyrightText: 2026 The Officina SDV Authors
-->

# Unit tests of the harness

`tests/`

These tests check the harness itself. They need no Zenoh router and no acc-demo build, and they run in the `ci` workflow. The end-to-end scenarios are not here: they are in [`../src/officina_validation/scenarios.py`](../src/README.md) and run with `make scenarios`.

| File | Covers |
|---|---|
| `test_vehicle_model.py` | The vehicle follows the request with a lag, coasts when the request is stale or cancelled, radar range, collision detection |
| `test_verdict.py` | Pass, fail and blocked rules, `verdict.json`, the JUnit mapping, the sha256 manifest and its tamper detection |
| `test_evaluation.py` | Reaction time, silence detection, settle time and the other trace functions used by the checks |
| `test_payload.py` | Text payload parsing and formatting; the acceleration key names its unit |

## Run

From the repository root:

```bash
make test
```

`make test` creates the environment from `uv.lock` first, then runs pytest on this folder.
