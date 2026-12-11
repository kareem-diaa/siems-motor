"""Window features: hand-computed examples."""

import math

import numpy as np
import pytest

from backend.app.analytics import features as ft
from backend.app.analytics.series import Frame
from backend.app.schema import Reading


def frame_of(rows: list[dict], state: str = "LOADED") -> Frame:
    readings = []
    for i, row in enumerate(rows):
        reading = Reading.from_payload({"device_id": "t", "ts": 2e9 + i, **row}, rx_ts=0.0)
        reading.state = state
        readings.append(reading)
    return Frame.from_readings(readings)


def test_imbalance_is_nema_max_deviation_over_mean():
    # mean 10, largest deviation 1 → 10 %
    assert ft.imbalance_nema([9.0, 10.0, 11.0]) == pytest.approx(10.0)
    assert ft.imbalance_nema([10.0, 10.0, 10.0]) == 0.0
    assert math.isnan(ft.imbalance_nema([10.0, math.nan, math.nan]))  # single phase


def test_features_of_a_hand_made_window():
    rows = [{"ia": 2.0, "ib": 2.0, "ic": 3.0, "p_w": 1000.0, "pf": 0.8, "rpm": 1000,
             "vib_rms": 0.1, "temp_c": 50.0, "temp_amb_c": 30.0}] * 4
    out = ft.features_of(frame_of(rows))
    assert out["i_rms_c"] == 3.0
    # phases 2, 2, 3 → mean 7/3, largest deviation 2/3 → 28.57 %
    assert out["imbalance_pct"] == pytest.approx(28.5714, abs=1e-3)
    assert out["p_per_rpm"] == pytest.approx(1.0)  # 1000 W / 1000 rpm
    assert out["temp_rise"] == pytest.approx(20.0)  # 50 - 30
    assert out["i_std"] == pytest.approx(0.0)


def test_temp_rise_without_ambient_uses_the_reference():
    out = ft.features_of(frame_of([{"ia": 1.0, "temp_c": 45.0}] * 3), temp_ref=35.0)
    assert out["temp_rise"] == pytest.approx(10.0)
    assert math.isnan(ft.features_of(frame_of([{"ia": 1.0, "temp_c": 45.0}] * 3))["temp_rise"])


def test_single_phase_features_missing_are_nan_not_zero():
    out = ft.features_of(frame_of([{"ia": 2.0, "p_w": 400.0}] * 3))
    assert out["i_rms_a"] == 2.0
    assert math.isnan(out["i_rms_b"]) and math.isnan(out["imbalance_pct"])
    assert math.isnan(out["vib_rms_mean"]) and math.isnan(out["p_per_rpm"])


def test_window_needs_steady_rows_of_one_state():
    rows = [{"ia": 2.0, "p_w": 500.0}] * 40
    assert ft.window_ending(frame_of(rows), 2e9 + 35) is not None
    assert ft.window_ending(frame_of(rows, state="STOPPED"), 2e9 + 35) is None
    assert ft.window_ending(frame_of(rows, state="STARTING"), 2e9 + 35) is None
    assert ft.window_ending(frame_of(rows[:10]), 2e9 + 9) is None  # too few rows
    mixed = frame_of(rows)
    mixed.state[20:] = "LIGHT"  # half loaded, half light: no single state dominates
    assert ft.window_ending(mixed, 2e9 + 35) is None


def test_build_windows_strides_every_five_seconds():
    windows = ft.build_windows(frame_of([{"ia": 2.0, "p_w": 500.0}] * 100))
    assert len(windows) == 14  # ends at 30, 35, ... 95 s (the last one before 99 s)
    assert np.allclose(np.diff(windows.t_end), 5.0)
