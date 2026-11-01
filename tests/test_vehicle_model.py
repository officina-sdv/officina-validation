# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""Unit tests for the headless longitudinal vehicle model."""

import pytest

from officina_validation.vehicle_model import LeadVehicle, ModelParams, VehicleModel


def run(model: VehicleModel, t_start: float, t_end: float, dt: float = 0.01, request: float | None = None) -> float:
    t = t_start
    while t < t_end - 1e-9:
        t += dt
        if request is not None:
            model.set_request(request, t)
        model.step(t)
    return t


def test_starts_at_initial_speed_without_moving_time():
    model = VehicleModel(ModelParams(), speed_kph=72.0, t0=0.0)
    assert model.speed_kph == pytest.approx(72.0)
    assert model.speed_mps == pytest.approx(20.0)
    assert model.position_m == 0.0


def test_follows_acceleration_request_with_lag():
    model = VehicleModel(ModelParams(lag_s=0.3), speed_kph=36.0, t0=0.0)
    run(model, 0.0, 3.0, request=1.0)
    # After many lag constants the realised acceleration equals the request.
    assert model.acceleration_mps2 == pytest.approx(1.0, abs=1e-3)
    # About 1 m/s^2 for 3 s minus the lag (~0.3 s): +2.7 m/s.
    assert model.speed_mps == pytest.approx(10.0 + 2.7, abs=0.1)


def test_request_beyond_physical_limits_is_saturated():
    params = ModelParams()
    model = VehicleModel(params, speed_kph=100.0, t0=0.0)
    run(model, 0.0, 2.0, request=-50.0)
    assert model.acceleration_mps2 >= params.max_braking_mps2 - 1e-9


def test_coasts_down_when_the_request_goes_stale():
    params = ModelParams(request_timeout_s=0.1)
    model = VehicleModel(params, speed_kph=90.0, t0=0.0)
    t = run(model, 0.0, 1.0, request=0.5)
    assert model.adas_in_control(t)
    # Request stops: the last value must not be held.
    speed_at_loss = model.speed_kph
    t = run(model, t, t + 3.0)
    assert not model.adas_in_control(t)
    assert model.acceleration_mps2 < 0.0
    assert model.speed_kph < speed_at_loss - 2.0


def test_coasts_down_while_cancelled_even_if_requests_continue():
    model = VehicleModel(ModelParams(), speed_kph=90.0, t0=0.0)
    t = run(model, 0.0, 0.5, request=1.0)
    model.set_cancel(True, t)
    t = run(model, t, t + 2.0, request=1.0)
    assert not model.adas_in_control(t)
    assert model.acceleration_mps2 < 0.0
    model.set_cancel(False, t)
    t = run(model, t, t + 2.0, request=1.0)
    assert model.adas_in_control(t)
    assert model.acceleration_mps2 == pytest.approx(1.0, abs=0.01)


def test_never_on_request_coasts():
    model = VehicleModel(ModelParams(), speed_kph=50.0, t0=0.0)
    run(model, 0.0, 1.0)
    assert model.speed_kph < 50.0


def test_speed_never_negative():
    model = VehicleModel(ModelParams(), speed_kph=5.0, t0=0.0)
    run(model, 0.0, 5.0, request=-3.0)
    assert model.speed_mps == 0.0


def test_radar_reports_gap_to_lead_vehicle_within_range():
    model = VehicleModel(ModelParams(radar_range_m=150.0), speed_kph=72.0, t0=0.0,
                         lead=LeadVehicle(gap_m=60.0, speed_kph=36.0))
    assert model.radar_distance_m == pytest.approx(60.0)
    run(model, 0.0, 1.0, request=0.0)
    # Closing at about 10 m/s.
    assert model.radar_distance_m == pytest.approx(50.0, abs=0.5)


def test_radar_reports_no_obstacle_beyond_range_or_without_lead():
    far = VehicleModel(ModelParams(radar_range_m=150.0), speed_kph=50.0, t0=0.0,
                       lead=LeadVehicle(gap_m=200.0, speed_kph=50.0))
    assert far.radar_distance_m == -1.0
    alone = VehicleModel(ModelParams(), speed_kph=50.0, t0=0.0)
    assert alone.radar_distance_m == -1.0


def test_detects_collision_with_lead_vehicle():
    model = VehicleModel(ModelParams(), speed_kph=72.0, t0=0.0, lead=LeadVehicle(gap_m=5.0, speed_kph=0.0))
    run(model, 0.0, 1.0, request=0.0)
    assert model.collided
