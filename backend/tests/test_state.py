"""Motor state tag."""

import pytest

from backend.app.analytics.state import StateThresholds, StateTracker
from backend.app.schema import MotorState as S
from backend.app.schema import Reading
from backend.app.sources.faults import Fault, FaultType
from backend.app.sources.simulator import CYCLE_S, MotorModel
from backend.tests.helpers import tagged


def states(readings):
    return [r.state for r in readings]


def test_duty_cycle_is_tagged_in_every_cycle():
    r = tagged(MotorModel(), 2 * CYCLE_S)
    for base in (0, CYCLE_S):
        assert states(r[base : base + 5]) == [S.STARTING] * 5
        assert set(states(r[base + 5 : base + 85])) == {S.LOADED}
        assert set(states(r[base + 85 : base + 100])) == {S.LIGHT}
        assert set(states(r[base + 100 : base + 120])) == {S.STOPPED}


def test_continuous_mode_never_stops():
    model = MotorModel(duty_cycle=False)
    assert set(states(tagged(model, 150))) == {S.LOADED}
    model.set_mode("duty_cycle")
    assert model.mode == "duty_cycle"


def test_mode_switch_changes_behaviour():
    model = MotorModel()
    tagged(model, 30)
    model.set_mode("continuous")
    assert set(states(tagged(model, 200))) == {S.LOADED}
    with pytest.raises(ValueError):
        model.set_mode("sometimes")


def test_idle_running_is_light_not_loaded():
    model = MotorModel(duty_cycle=False)
    model.inject(Fault(type=FaultType.IDLE_RUNNING, severity=1, ramp_s=0))
    assert set(states(tagged(model, 30))) == {S.LIGHT}


def test_motor_already_running_when_we_start_listening_is_not_starting():
    tracker = StateTracker(StateThresholds(rated_i=2.5))
    reading = Reading.from_payload({"device_id": "a", "ts": 1.0, "ia": 2.3}, rx_ts=1.0)
    assert tracker.update(reading) is S.LOADED


def test_single_phase_and_missing_currents():
    tracker = StateTracker(StateThresholds(rated_i=2.5))
    one_phase = Reading.from_payload({"device_id": "a", "ts": 1.0, "ia": 0.0}, rx_ts=1.0)
    assert tracker.update(one_phase) is S.STOPPED
    no_current = Reading.from_payload({"device_id": "a", "ts": 2.0, "va": 230.0}, rx_ts=2.0)
    assert tracker.update(no_current) is None
