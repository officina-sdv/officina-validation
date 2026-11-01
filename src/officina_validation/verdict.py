# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Scenario verdicts, JUnit XML and sha256 digest manifests."""

import enum
import hashlib
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = "manifest.sha256"


class Verdict(enum.Enum):
    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class ScenarioResult:
    name: str
    verdict: Verdict
    reason: str = ""
    duration_s: float = 0.0
    metrics: dict = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)

    @classmethod
    def from_checks(cls, name: str, checks: list[Check], metrics: dict, duration_s: float) -> "ScenarioResult":
        failed = [c.name for c in checks if not c.passed]
        if not checks:
            return cls(name, Verdict.FAIL, "no checks were evaluated", duration_s, metrics, checks)
        if failed:
            return cls(name, Verdict.FAIL, "failed: " + ", ".join(failed), duration_s, metrics, checks)
        return cls(name, Verdict.PASS, "all checks passed", duration_s, metrics, checks)

    @classmethod
    def blocked(cls, name: str, reason: str) -> "ScenarioResult":
        return cls(name, Verdict.BLOCKED, reason)

    def to_dict(self) -> dict:
        return {
            "scenario": self.name,
            "verdict": self.verdict.value,
            "reason": self.reason,
            "duration_s": round(self.duration_s, 3),
            "metrics": self.metrics,
            "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in self.checks],
        }


def write_verdict(result: ScenarioResult, path: Path) -> None:
    path.write_text(json.dumps(result.to_dict(), indent=2, sort_keys=False) + "\n")


def write_junit(results: list[ScenarioResult], path: Path, suite_name: str = "officina-validation") -> None:
    suite = ET.Element(
        "testsuite",
        name=suite_name,
        tests=str(len(results)),
        failures=str(sum(r.verdict is Verdict.FAIL for r in results)),
        errors="0",
        skipped=str(sum(r.verdict is Verdict.BLOCKED for r in results)),
        time=f"{sum(r.duration_s for r in results):.3f}",
    )
    for result in results:
        case = ET.SubElement(suite, "testcase", classname=f"{suite_name}.scenarios", name=result.name,
                             time=f"{result.duration_s:.3f}")
        if result.verdict is Verdict.FAIL:
            failure = ET.SubElement(case, "failure", message=result.reason)
            failure.text = "\n".join(f"{c.name}: {'ok' if c.passed else 'FAILED'} {c.detail}" for c in result.checks)
        elif result.verdict is Verdict.BLOCKED:
            ET.SubElement(case, "skipped", message=result.reason)
        if result.metrics:
            out = ET.SubElement(case, "system-out")
            out.text = json.dumps(result.metrics, sort_keys=True)
    root = ET.Element("testsuites")
    root.append(suite)
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(directory: Path, name: str = MANIFEST_NAME) -> dict[str, str]:
    """Writes "<sha256>  <relative path>" for every file below directory, sorted by path.

    The format is the one of sha256sum, so "sha256sum -c manifest.sha256" verifies it.
    """
    directory = Path(directory)
    digests = {
        path.relative_to(directory).as_posix(): _sha256(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.name != name
    }
    lines = [f"{digest}  {relative}" for relative, digest in sorted(digests.items())]
    (directory / name).write_text("\n".join(lines) + ("\n" if lines else ""))
    return digests


def verify_manifest(directory: Path, name: str = MANIFEST_NAME) -> list[str]:
    """Returns the files whose digest no longer matches the manifest."""
    directory = Path(directory)
    mismatches = []
    for line in (directory / name).read_text().splitlines():
        digest, relative = line.split("  ", 1)
        path = directory / relative
        if not path.is_file() or _sha256(path) != digest:
            mismatches.append(relative)
    return mismatches
