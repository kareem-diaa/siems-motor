"""Threshold alerts."""

from backend.app.analytics.rules import RuleEngine
from backend.app.analytics.series import derive_one
from backend.app.claims import Claim
from backend.app.schema import MotorState, Reading
from backend.app.sources.faults import Fault, FaultType
from backend.app.sources.simulator import CYCLE_S, MotorModel
from backend.tests.helpers import tagged


class Run:
    """Feeds a model through a RuleEngine and remembers every alert by id."""

    def __init__(self) -> None:
        self.model = MotorModel()
        self.engine = RuleEngine()
        self.alerts: dict[str, object] = {}
        self.t = 0

    def go(self, seconds: int) -> None:
        for reading in tagged_from(self.model, seconds, self.t):
            for alert in self.engine.update(reading, derive_one(reading), Claim.SIMULATED, None):
                self.alerts[alert.id] = alert
        self.t += seconds


def tagged_from(model: MotorModel, seconds: int, _start: int):
    """Same tagging as the runtime. A fresh tracker per call is fine: calls are 20+ s apart."""
    return tagged(model, seconds)


def of_type(run: Run, kind: str) -> list:
    return [a for a in run.alerts.values() if a.type == kind]


def test_healthy_duty_cycles_raise_nothing():
    run = Run()
    run.go(5 * CYCLE_S)
    assert run.alerts == {}


def test_imbalance_opens_after_debounce_and_closes_when_cleared():
    run = Run()
    run.go(30)
    run.model.inject(Fault(type=FaultType.PHASE_IMBALANCE, severity=0.8, ramp_s=5))
    run.go(20)
    (alert,) = of_type(run, "imbalance")
    assert alert.ended is None and alert.severity in ("warning", "critical")
    assert 30 <= alert.started - run.model.start_ts <= 40  # within 10 s of the injection
    assert "Consistent with" in alert.explanation and alert.claim is Claim.SIMULATED
    run.model.clear_faults()
    run.go(20)
    assert alert.ended is not None and "Lasted" in alert.explanation


def test_sensor_dropout_alert_names_the_field():
    run = Run()
    run.go(30)
    fault = Fault(type=FaultType.SENSOR_DROPOUT, severity=1, ramp_s=0, fields=["vib_rms"])
    run.model.inject(fault)
    run.go(10)
    (alert,) = of_type(run, "sensor_dropout")
    assert "vib_rms" in alert.explanation and alert.ended is None
    run.model.clear_faults()
    run.go(10)
    assert alert.ended is not None


def test_a_sensor_that_never_existed_is_not_a_dropout():
    engine = RuleEngine()
    for t in range(10):  # single-phase demo: only ia and p_w
        r = Reading.from_payload({"device_id": "a", "ts": 1e9 + t, "ia": 2.0, "p_w": 900.0}, 0.0)
        r.state = MotorState.LOADED
        assert engine.update(r, derive_one(r), Claim.MEASURED, None) == []


def test_over_temperature_is_critical():
    engine, opened = RuleEngine(), []
    for t in range(3):
        r = Reading.from_payload({"device_id": "a", "ts": 1e9 + t, "temp_c": 90.0}, 0.0)
        opened += engine.update(r, derive_one(r), Claim.MEASURED, "s1")
    assert [(a.type, a.severity, a.session_id) for a in opened] == [
        ("over_temperature", "critical", "s1")
    ]
