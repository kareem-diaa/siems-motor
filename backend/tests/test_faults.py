"""Each fault must change the signals the physics would change, and leave the others alone."""

from statistics import mean

import pytest
from pydantic import ValidationError

from backend.app.schema import Reading
from backend.app.sources.faults import Fault, FaultType
from backend.app.sources.simulator import MotorModel


def run(fault: Fault | None = None, seconds: int = 120) -> list[Reading]:
    """Constant load, so a faulty run compares directly with a healthy one."""
    model = MotorModel(duty_cycle=False)
    if fault:
        model.inject(fault)
    return [Reading.from_payload(model.step(), rx_ts=0.0) for _ in range(seconds)]


def avg(readings: list[Reading], field: str) -> float:
    return mean(getattr(r, field) for r in readings)


def ratio(a: list[Reading], b: list[Reading], field: str) -> float:
    return avg(a, field) / avg(b, field)


def current_imbalance_pct(r: Reading) -> float:
    amps = (r.ia, r.ib, r.ic)
    return max(abs(i - mean(amps)) for i in amps) / mean(amps) * 100


def full(fault_type: FaultType) -> Fault:
    return Fault(type=fault_type, severity=1, ramp_s=0)


def test_bearing_friction():
    good, bad = run(seconds=5000), run(full(FaultType.BEARING_FRICTION), 5000)
    assert ratio(bad, good, "vib_rms") == pytest.approx(5.0, rel=0.05)
    assert ratio(bad, good, "ia") == pytest.approx(1.06, abs=0.005)
    assert ratio(bad, good, "rpm") == pytest.approx(0.99, abs=0.001)
    assert avg(bad, "p_w") / avg(bad, "rpm") > 1.05 * avg(good, "p_w") / avg(good, "rpm")
    # slow: little after 1 min, +12 °C in the end
    assert bad[60].temp_c - good[60].temp_c < 3
    assert avg(bad[-100:], "temp_c") - avg(good[-100:], "temp_c") == pytest.approx(12, abs=0.5)


def test_blocked_ventilation_heats_at_unchanged_current():
    good, bad = run(seconds=6000), run(full(FaultType.BLOCKED_VENTILATION), 6000)
    assert avg(bad[-100:], "temp_c") - avg(good[-100:], "temp_c") == pytest.approx(20, abs=1)
    for field in ("ia", "p_w", "rpm", "vib_rms"):
        assert ratio(bad, good, field) == pytest.approx(1.0, abs=0.001)


def test_phase_imbalance():
    good, bad = run(), run(full(FaultType.PHASE_IMBALANCE))
    assert ratio(bad, good, "vb") == pytest.approx(0.95, abs=0.002)
    assert ratio(bad, good, "va") == pytest.approx(1.0, abs=0.002)
    assert mean(map(current_imbalance_pct, good)) < 1.5
    assert mean(map(current_imbalance_pct, bad)) == pytest.approx(15, abs=1)


def test_idle_running():
    good, bad = run(), run(full(FaultType.IDLE_RUNNING))
    assert ratio(bad, good, "p_w") < 0.4
    assert ratio(bad, good, "ia") < 0.7
    assert 0.2 < avg(bad, "pf") < 0.4
    assert avg(bad, "rpm") > 1490


def test_sensor_dropout_omits_only_the_chosen_fields():
    fault = Fault(type="sensor_dropout", severity=1, ramp_s=0, fields=["rpm", "vib_rms"])
    for r in run(fault):
        assert r.rpm is None and r.vib_rms is None
        assert r.ia is not None and r.temp_c is not None


def test_partial_dropout_is_intermittent():
    missing = [r.temp_c is None for r in run(Fault(type="sensor_dropout", severity=0.5, ramp_s=0))]
    assert 0.3 < mean(missing) < 0.7


def test_severity_scales_and_ramps_in():
    half = Fault(type="bearing_friction", severity=0.5, ramp_s=100)
    assert [half.level(t) for t in (0, 50, 100, 500)] == [0, 0.25, 0.5, 0.5]
    r = run(half, 200)
    assert r[0].vib_rms < r[50].vib_rms < r[150].vib_rms


def test_faults_combine_and_clear():
    model = MotorModel(duty_cycle=False)
    model.inject(full(FaultType.BEARING_FRICTION))
    model.inject(full(FaultType.PHASE_IMBALANCE))
    both = Reading.from_payload(model.step(), rx_ts=0.0)
    assert both.vib_rms > 0.2 and current_imbalance_pct(both) > 12
    model.clear_faults()
    healthy = Reading.from_payload(model.step(), rx_ts=0.0)
    assert model.faults == []
    assert healthy.vib_rms < 0.07 and current_imbalance_pct(healthy) < 3


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "explosion", "severity": 1},
        {"type": "idle_running", "severity": 1.5},
        {"type": "idle_running", "severity": 1, "ramp_s": -1},
        {"type": "sensor_dropout", "severity": 1, "fields": ["device_id"]},
        {"type": "sensor_dropout", "severity": 1, "fields": []},
    ],
)
def test_invalid_faults_are_rejected(bad):
    with pytest.raises(ValidationError):
        Fault(**bad)
