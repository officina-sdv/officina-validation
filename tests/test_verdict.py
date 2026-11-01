# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Unit tests for verdicts, JUnit output and digest manifests."""

import hashlib
import json
import xml.etree.ElementTree as ET

from officina_validation.verdict import (
    Check,
    ScenarioResult,
    Verdict,
    verify_manifest,
    write_junit,
    write_manifest,
    write_verdict,
)


def test_all_checks_passing_gives_pass():
    result = ScenarioResult.from_checks("s", [Check("a", True, ""), Check("b", True, "")], {}, 1.0)
    assert result.verdict is Verdict.PASS


def test_one_failing_check_gives_fail_and_names_it():
    result = ScenarioResult.from_checks("s", [Check("a", True, ""), Check("gap", False, "too close")], {}, 1.0)
    assert result.verdict is Verdict.FAIL
    assert "gap" in result.reason


def test_no_checks_is_not_a_pass():
    assert ScenarioResult.from_checks("s", [], {}, 0.0).verdict is Verdict.FAIL


def test_blocked_carries_its_reason():
    result = ScenarioResult.blocked("s", "acc-demo is not built")
    assert result.verdict is Verdict.BLOCKED
    assert result.reason == "acc-demo is not built"


def test_verdict_json(tmp_path):
    result = ScenarioResult.from_checks("nominal", [Check("hold", True, "ok")], {"max": 1.5}, 2.0)
    path = tmp_path / "verdict.json"
    write_verdict(result, path)
    data = json.loads(path.read_text())
    assert data["scenario"] == "nominal"
    assert data["verdict"] == "pass"
    assert data["metrics"] == {"max": 1.5}
    assert data["checks"] == [{"name": "hold", "passed": True, "detail": "ok"}]


def test_junit_maps_verdicts(tmp_path):
    results = [
        ScenarioResult.from_checks("ok", [Check("c", True, "")], {}, 1.0),
        ScenarioResult.from_checks("bad", [Check("c", False, "boom")], {}, 2.0),
        ScenarioResult.blocked("skip", "not built"),
    ]
    path = tmp_path / "junit.xml"
    write_junit(results, path)
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    assert suite.get("tests") == "3"
    assert suite.get("failures") == "1"
    assert suite.get("skipped") == "1"
    cases = {c.get("name"): c for c in suite.iter("testcase")}
    assert cases["ok"].find("failure") is None and cases["ok"].find("skipped") is None
    assert "c" in cases["bad"].find("failure").get("message")
    assert cases["skip"].find("skipped").get("message") == "not built"
    assert cases["bad"].get("time") == "2.000"


def test_manifest_lists_every_file_with_its_sha256(tmp_path):
    (tmp_path / "a.txt").write_text("alpha")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(b"\x00\x01")
    digests = write_manifest(tmp_path)
    assert digests == {
        "a.txt": hashlib.sha256(b"alpha").hexdigest(),
        "sub/b.bin": hashlib.sha256(b"\x00\x01").hexdigest(),
    }
    lines = (tmp_path / "manifest.sha256").read_text().splitlines()
    assert lines == [
        f"{hashlib.sha256(b'alpha').hexdigest()}  a.txt",
        f"{hashlib.sha256(bytes([0, 1])).hexdigest()}  sub/b.bin",
    ]


def test_manifest_verification_detects_tampering(tmp_path):
    (tmp_path / "a.txt").write_text("alpha")
    write_manifest(tmp_path)
    assert verify_manifest(tmp_path) == []
    (tmp_path / "a.txt").write_text("changed")
    assert verify_manifest(tmp_path) == ["a.txt"]
