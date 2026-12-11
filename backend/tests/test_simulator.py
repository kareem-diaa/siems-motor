"""Healthy motor physics. Uses the virtual clock, never the wall clock."""

from statistics import mean

from backend.app.schema import Reading
from backend.app.sources.simulator import CYCLE_S, LAB_MOTOR, MotorModel


def run(model: MotorModel, seconds: int) -> list[Reading]:
    return [Reading.from_payload(model.step(), rx_ts=0.0) for _ in range(seconds)]


def test_same_seed_same_data():
    a, b, other = (MotorModel(seed=s) for s in (1, 1, 2))
    data = [a.step() for _ in range(200)]
    assert data == [b.step() for _ in range(200)]
    assert data != [other.step() for _ in range(200)]


def test_cycle_goes_inrush_loaded_light_stopped_and_repeats():
    r = run(MotorModel(), 2 * CYCLE_S)
    for start in (0, CYCLE_S):
        inrush, loaded = r[start], r[start + 10 : start + 80]
        light, stopped = r[start + 86 : start + 99], r[start + 101 : start + 119]
        loaded_a = mean(x.ia for x in loaded)
        assert inrush.ia > 4 * loaded_a
        assert mean(x.ia for x in light) < 0.85 * loaded_a
        assert all(x.ia == 0 and x.p_w == 0 and x.rpm == 0 for x in stopped)


def test_light_tail_is_not_idle_running():
    r = run(MotorModel(), CYCLE_S)
    assert mean(x.p_w for x in r[86:99]) > 0.45 * mean(x.p_w for x in r[10:80])


def test_loaded_values_are_plausible_for_the_nameplate():
    r = run(MotorModel(duty_cycle=False), 120)
    assert all(225 < v < 236 for x in r for v in (x.va, x.vb, x.vc))
    assert 0.8 * LAB_MOTOR.rated_i < mean(x.ia for x in r) < LAB_MOTOR.rated_i
    assert 0.74 < mean(x.pf for x in r) < 0.82
    assert LAB_MOTOR.rated_rpm < mean(x.rpm for x in r) < LAB_MOTOR.sync_rpm
    assert 0.045 < mean(x.vib_rms for x in r) < 0.055


def test_power_factor_matches_its_definition_and_is_missing_when_stopped():
    for x in run(MotorModel(), CYCLE_S):
        if x.ia == 0:
            assert x.pf is None
        else:
            va = x.va * x.ia + x.vb * x.ib + x.vc * x.ic
            assert abs(x.p_w / va - x.pf) < 0.002


def test_energy_is_the_integral_of_power():
    r = run(MotorModel(), 600)
    assert abs(r[-1].energy_kwh - sum(x.p_w for x in r) / 3.6e6) < 1e-5


def test_temperature_is_stable_from_the_start():
    r = run(MotorModel(), 30 * CYCLE_S)
    first, last = r[:CYCLE_S], r[-CYCLE_S:]
    assert abs(mean(x.temp_c for x in first) - mean(x.temp_c for x in last)) < 2.0
    assert all(x.temp_c > x.temp_amb_c + 10 for x in r)


def test_timestamps_advance_one_simulated_second():
    r = run(MotorModel(start_ts=1_800_000_000.0), 5)
    assert [x.ts - 1_800_000_000.0 for x in r] == [0, 1, 2, 3, 4]
    assert [x.seq for x in r] == [0, 1, 2, 3, 4]
