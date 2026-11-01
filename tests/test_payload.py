# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Unit tests for the X-COM text payload codec and keys."""

import pytest

from officina_validation import keys
from officina_validation.payload import format_bool, format_number, parse_bool, parse_number


def test_numbers_round_trip():
    assert parse_number(format_number(-1.25)) == pytest.approx(-1.25)
    assert format_number(80) == "80.000"


def test_invalid_numbers_are_rejected():
    for text in ("", "abc", "nan", "inf"):
        assert parse_number(text) is None


def test_booleans():
    assert format_bool(True) == "true"
    assert parse_bool("True") is True
    assert parse_bool("0") is False
    assert parse_bool("x") is None


def test_acceleration_key_names_its_unit():
    assert keys.ACCELERATION_REQUEST.endswith("_mps2")
    assert keys.ACCELERATION_LIMITS_MPS2 == (-3.0, 2.0)
