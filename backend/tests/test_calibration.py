"""Calibration from a baseline, and the motor-state tag that follows from it."""

import pytest

from backend.app.analytics import calibration as cal
from backend.app.analytics.series import Frame
from backend.app.schema import MotorState as S
from backend.app.schema import Reading
from backend.app.sources.simulator import MotorModel
from backend.tests.helpers import frame_of


def light_motor(seconds: int, amps: float = 0.6, watts: float = 90.0) -> Frame:
    """A motor that normally runs at low current: far below any nameplate guess of 2.5 A."""
    readings = [
        Reading.from_payload({"device_id": "t", "ts": 2e9 + i, "ia": amps, "ib": amps,
                              "ic": amps, "p_w": watts}, rx_ts=0.0)
        for i in range(seconds)
    ]
    return Frame.from_readings(readings)


def test_baseline_calibration_finds_the_median_running_values():
    c = cal.from_baseline(frame_of(MotorModel(), 300), "s1")
    assert c.source == "baseline" and c.baseline_session_id == "s1"
    assert c.i_run_a == pytest.approx(2.3, abs=0.1) and 1200 < c.p_run_w < 1300
    assert c.idle_limit_w == pytest.approx(0.4 * c.p_run_w)


def test_a_light_running_motor_is_loaded_by_its_own_baseline_not_by_the_nameplate():
    frame = light_motor(120)
    # with nameplate thresholds (2.5 A) 0.6 A is "LIGHT"; calibrated, it is its normal load
    assert set(cal.retag(frame, cal.from_nameplate(2.5, 400, 0.8)).state) == {"LIGHT"}
    c = cal.from_baseline(frame)
    assert c.i_run_a == pytest.approx(0.6)
    assert set(cal.retag(frame, c).state[10:]) == {S.LOADED.value}


def test_baseline_without_a_running_motor_gives_nothing():
    assert cal.from_baseline(light_motor(100, amps=0.0, watts=0.0)) is None
    assert cal.from_baseline(light_motor(10)) is None  # too short


def test_nameplate_fallback_is_marked_and_uses_rated_power():
    c = cal.from_nameplate(2.5, 400, 0.8)
    assert c.source == "nameplate" and c.i_run_a == 2.5
    assert c.p_run_w == pytest.approx(3**0.5 * 400 * 2.5 * 0.8)
    assert c.thresholds.on_frac == 0.10


def test_inrush_and_run_down_do_not_pull_the_median():
    frame = frame_of(MotorModel(), 200)  # two duty cycles with starts and stops
    c = cal.from_baseline(frame)
    assert 2.2 < c.i_run_a < 2.4  # the loaded current, not the 5x inrush or the stopped zeros
