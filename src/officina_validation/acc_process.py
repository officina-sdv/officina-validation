# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Starts and stops the acc-demo processes (gateway and controller)."""

import os
import signal
import subprocess
from pathlib import Path

GATEWAY = Path("bazel-bin/src/acc/gateway/acc_gateway")
CONTROLLER = Path("bazel-bin/src/acc/controller/acc_controller")


class AccDemo:
    def __init__(self, root: Path, workdir: Path, connect: str) -> None:
        self.root = Path(root).resolve()
        self.workdir = Path(workdir).resolve()
        self.connect = connect
        self._processes: dict[str, subprocess.Popen] = {}
        self._logs = []

    @staticmethod
    def problem(root: Path) -> str | None:
        """Why acc-demo cannot be started from root, or None."""
        root = Path(root)
        if not root.is_dir():
            return f"acc-demo checkout not found at {root}"
        for binary in (GATEWAY, CONTROLLER):
            path = root / binary
            if not os.access(path, os.X_OK):
                return f"acc-demo is not built: {path} is missing (run 'bazelisk build //src/...' in {root})"
        if not (root / "config" / "mw_com_config.json").is_file():
            return f"acc-demo configuration not found in {root / 'config'}"
        return None

    def start(self) -> None:
        self.workdir.mkdir(parents=True, exist_ok=True)
        kvs = self.workdir / "kvs"
        kvs.mkdir(exist_ok=True)
        config = self.root / "config"
        commands = {
            "acc_gateway": [str(self.root / GATEWAY), "--connect", self.connect,
                            "--service_instance_manifest", str(config / "mw_com_config.json")],
            "acc_controller": [str(self.root / CONTROLLER), "--kvs-dir", str(kvs),
                               "--service_instance_manifest", str(config / "mw_com_config.json")],
        }
        for name, command in commands.items():
            log = (self.workdir / f"{name}.log").open("wb")
            self._logs.append(log)
            env = dict(os.environ, MW_LOG_CONFIG_FILE=str(config / f"logging_{name.removeprefix('acc_')}.json"))
            self._processes[name] = subprocess.Popen(command, cwd=self.workdir, stdout=log,
                                                     stderr=subprocess.STDOUT, env=env)

    def alive(self) -> dict[str, bool]:
        return {name: p.poll() is None for name, p in self._processes.items()}

    def kill(self, sig: int = signal.SIGKILL) -> None:
        """Sends a signal to both processes at once (an ECU that goes silent)."""
        for process in self._processes.values():
            if process.poll() is None:
                process.send_signal(sig)

    def stop(self, timeout_s: float = 3.0) -> None:
        self.kill(signal.SIGTERM)
        for process in self._processes.values():
            try:
                process.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for log in self._logs:
            log.close()
        self._processes.clear()
        self._logs.clear()
