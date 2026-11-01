# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Unit tests for the trace evaluation used by the scenario verdicts."""

import pytest

from officina_validation.evaluation import (
    first_at_or_after,
    holds_within,
    reaction_time_s,
    settle_time_s,
    silence_detected_at,
    time_gap_s,
    values_after,
)


def test_first_at_or_after():
    assert first_at_or_after([0.1, 0.2, 0.5], 0.15) == 0.2
    assert first_at_or_after([0.1, 0.2], 0.3) is None


def test_reaction_time_from_last_sample_to_first_cancel():
    cancels = [1.0, 5.042, 5.062]
    assert reaction_time_s(last_sample_t=5.0, cancel_times=cancels) == pytest.approx(0.042)


def test_reaction_time_none_without_cancel():
    assert reaction_time_s(last_sample_t=5.0, cancel_times=[1.0, 2.0]) is None


def test_silence_detected_when_outputs_stop():
    outputs = [i * 0.02 for i in range(101)]  # until 2.0 s
    detected = silence_detected_at(outputs, timeout_s=0.1, t_end=3.0)
    assert detected == pytest.approx(2.1)


def test_no_silence_while_outputs_continue():
    outputs = [i * 0.02 for i in range(151)]  # until 3.0 s
    assert silence_detected_at(outputs, timeout_s=0.1, t_end=3.0) is None


def test_silence_detected_with_no_output_at_all():
    assert silence_detected_at([], timeout_s=0.1, t_end=1.0, t_start=0.0) == pytest.approx(0.1)


def test_settle_time_is_last_entry_into_the_band():
    samples = [(0.0, 70.0), (1.0, 79.0), (2.0, 82.0), (3.0, 79.5), (4.0, 80.2), (5.0, 80.0)]
    assert settle_time_s(samples, target=80.0, tolerance=1.0, t_from=0.0) == pytest.approx(3.0)


def test_settle_time_none_when_it_ends_outside():
    samples = [(0.0, 70.0), (1.0, 80.0), (2.0, 85.0)]
    assert settle_time_s(samples, target=80.0, tolerance=1.0, t_from=0.0) is None


def test_holds_within_window():
    samples = [(0.0, 79.0), (1.0, 80.4), (2.0, 79.7), (3.0, 81.5)]
    assert holds_within(samples, 80.0, 1.0, 0.5, 2.5)
    assert not holds_within(samples, 80.0, 1.0, 0.5, 3.5)
    assert not holds_within(samples, 80.0, 1.0, 10.0, 11.0)  # no samples is not a hold


def test_values_after():
    samples = [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)]
    assert values_after(samples, 1.0) == [2.0, 3.0]


def test_time_gap():
    assert time_gap_s(36.0, 20.0) == pytest.approx(1.8)
    assert time_gap_s(10.0, 0.0) == float("inf")
