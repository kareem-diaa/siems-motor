"""Energy, idle waste and projection: the money and CO₂ are always kWh × the locked constants."""

import math

import pytest

from backend.app import constants as c
from backend.app.analytics import calibration as cal
from backend.app.analytics import energy as en
from backend.app.analytics.series import Frame
from backend.app.schema import Reading
from backend.app.sources.faults import Fault, FaultType
from backend.app.sources.simulator import MotorModel
from backend.tests.helpers import frame_of

CAL = cal.Calibration(source="baseline", i_run_a=2.0, p_run_w=1000.0)  # idle below 400 W


def steady(watts: list[float], amps: float = 2.0) -> Frame:
    rows = [
        Reading.from_payload({"device_id": "t", "ts": 2e9 + i, "ia": amps, "ib": amps,
                              "ic": amps, "p_w": w}, rx_ts=0.0)
        for i, w in enumerate(watts)
    ]
    return Frame.from_readings(rows)


def assert_money(block: dict) -> None:
    kwh = block["kwh"]
    assert math.isclose(block["egp"], kwh * 2.55, rel_tol=1e-9)
    assert math.isclose(block["usd"], kwh * 2.55 / 53.0, rel_tol=1e-9)
    assert math.isclose(block["kgco2"], kwh * 0.411, rel_tol=1e-9)


def test_kwh_by_integration_of_a_constant_power():
    result = en.session_energy(steady([1000.0] * 3601))  # 1 kW for 3600 s
    assert result["kwh"] == pytest.approx(1.0)
    assert result["duration_s"] == 3600
    assert_money(result)


def test_locked_example_through_the_helper():
    block = en.money(23_100)
    assert round(block["egp"]) == 58_905 and round(block["usd"]) == 1_111
    assert round(block["kgco2"]) == 9_494


def test_idle_energy_counts_only_long_enough_low_power_running():
    # 30 s of 100 W (idle), 30 s of 1000 W (normal), 10 s of 100 W (too short to be idle)
    frame = steady([100.0] * 30 + [1000.0] * 30 + [100.0] * 10)
    idle = en.idle_energy(frame, CAL)
    assert idle["episodes"] == 1
    assert idle["seconds"] == pytest.approx(29.0)
    assert idle["kwh"] == pytest.approx(100.0 * 29 / 3.6e6)
    assert_money(idle)


def test_stopped_motor_is_not_idle_running():
    frame = steady([0.0] * 60, amps=0.0)
    idle = en.idle_energy(frame, CAL)
    assert idle["episodes"] == 0 and idle["kwh"] == 0


def test_no_power_reference_means_no_idle_figure_not_zero():
    assert en.idle_energy(steady([100.0] * 60), cal.Calibration("baseline", 2.0, None)) is None


def test_idle_fault_in_the_simulator_gives_idle_kwh_and_matching_money():
    model = MotorModel(duty_cycle=False)
    healthy = frame_of(model, 120)
    calibration = cal.from_baseline(healthy)
    model.inject(Fault(type=FaultType.IDLE_RUNNING, severity=1, ramp_s=0))
    frame = frame_of(model, 240)
    idle = en.idle_energy(frame, calibration)
    assert idle["kwh"] > 0 and idle["episodes"] == 1 and idle["seconds"] > 200
    assert_money(idle)
    assert en.idle_energy(healthy, calibration)["kwh"] == 0


def test_projection_is_labelled_by_formula_and_scales_to_6000_hours():
    p = en.projection(kwh=0.5, duration_s=1800.0, idle_kwh=0.1)  # half an hour
    assert p["hours_per_year"] == 6000
    assert p["kwh"] == pytest.approx(0.5 * 6000 / 0.5)
    assert p["idle"]["kwh"] == pytest.approx(0.1 * 6000 / 0.5)
    assert "6,000 h/yr" in p["formula"]
    assert_money(p)
    assert en.projection(1.0, 0.0) is None


def test_session_energy_carries_idle_and_projection_only_with_a_calibration():
    frame = steady([1000.0] * 100)
    assert en.session_energy(frame)["idle"] is None
    with_cal = en.session_energy(frame, CAL)
    assert with_cal["idle"]["kwh"] == 0 and with_cal["projection"]["kwh"] > 0
