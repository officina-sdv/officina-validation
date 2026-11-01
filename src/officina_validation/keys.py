# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors
"""X-COM (Zenoh) key expressions of the ACC interface. Payloads are UTF-8 text."""

# Vehicle -> ACC
CLOCK_STATUS = "vehicle/status/clock_status"  # elapsed time, s
VELOCITY_STATUS = "vehicle/status/velocity_status"  # vehicle speed, km/h
ENGAGE_REQUEST = "vehicle/control/cc_engage_req"  # driver engage request, bool
DELTA_SPEED = "vehicle/control/delta_speed"  # set speed change, km/h
OBSTACLE_DISTANCE = "adas/radar_sensor/near_obstacle_distance"  # m, -1 = none
ENGAGE_STATUS = "vcu/control/cc_engage_sts"  # cruise control engaged, bool

# ACC -> vehicle
TARGET_SPEED = "adas/cruise_control/target_speed"  # set speed, km/h
ACCELERATION_REQUEST = "adas/cruise_control/acceleration_request_mps2"  # m/s^2
ACCELERATION_REQUEST_COMPAT = "adas/cruise_control/thruttle_req"  # same value, historical spelling
CANCEL_REQUEST = "adas/cruise_control/cancel_req"  # bool

ACCELERATION_LIMITS_MPS2 = (-3.0, 2.0)

#: Periodic inputs supervised by the ACC freshness watchdog.
PERIODIC_INPUTS = (CLOCK_STATUS, VELOCITY_STATUS, OBSTACLE_DISTANCE, ENGAGE_STATUS)
OUTPUTS = (TARGET_SPEED, ACCELERATION_REQUEST, ACCELERATION_REQUEST_COMPAT, CANCEL_REQUEST)
