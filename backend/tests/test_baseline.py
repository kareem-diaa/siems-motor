"""Baseline, live curve, deviations and energy, on simulator data."""

import math

from backend.app.analytics import baseline as bl
from backend.app.analytics.energy import session_energy
from backend.app.analytics.series import Frame
from backend.app.schema import Reading
from backend.app.sources.faults import Fault
from backend.app.sources.simulator import CYCLE_S, MotorModel
from backend.tests.helpers import frame_of


def healthy_baseline() -> Frame:
    return frame_of(MotorModel(seed=1), 8 * CYCLE_S)


def deviations(base: Frame, live: Frame, signal: str) -> list[dict]:
    model = bl.build_baseline(base, signal)
    x, y, judged = bl.live_curve(live, model, signal)
    median, lo, hi = bl.band_on(x, model)
    return bl.find_deviations(x, y, median, lo, hi, judged, signal)


def test_duty_cycle_gives_a_cycle_baseline():
    model = bl.build_baseline(healthy_baseline(), "i_mean")
    assert (model.kind, model.cycles, model.length_s) == ("cycle", 7, CYCLE_S)
    assert len(model.median) == CYCLE_S // 5
    assert model.median[0] > 2 * model.median[10]  # start-up inrush
    assert model.median[22] < 0.01  # stopped
    assert all(model.lo <= model.median) and all(model.median <= model.hi)


def test_too_little_data_gives_no_baseline():
    assert bl.build_baseline(frame_of(MotorModel(), 20), "i_mean") is None
    few = bl.build_baseline(frame_of(MotorModel(), 3 * CYCLE_S), "i_mean")
    assert few.kind == "steady"  # not enough complete cycles: LOADED readings only


def test_healthy_run_stays_inside_the_band():
    live = frame_of(MotorModel(seed=7), 5 * CYCLE_S)
    for signal in ("i_mean", "p_w", "vib_rms", "rpm"):
        assert deviations(healthy_baseline(), live, signal) == [], signal


def test_bearing_fault_leaves_the_band():
    model = MotorModel(seed=7)
    model.inject(Fault(type="bearing_friction", severity=0.8, ramp_s=20))
    found = deviations(healthy_baseline(), frame_of(model, 5 * CYCLE_S), "vib_rms")
    assert found and found[0]["direction"] == "above"
    assert found[0]["pct"] > 100 and found[0]["duration_s"] >= bl.MIN_DEVIATION_S


def test_steady_baseline_compares_the_last_five_minutes():
    base = frame_of(MotorModel(seed=1, duty_cycle=False), 600)
    model = bl.build_baseline(base, "vib_rms")
    assert model.kind == "steady" and model.lo < model.median < model.hi
    sick = MotorModel(seed=7, duty_cycle=False)
    sick.inject(Fault(type="bearing_friction", severity=1, ramp_s=0))
    found = deviations(base, frame_of(sick, 400), "vib_rms")
    assert len(found) == 1 and found[0]["duration_s"] > 250


def test_cycle_baseline_needs_starts_in_the_live_data():
    model = bl.build_baseline(healthy_baseline(), "i_mean")
    assert bl.live_curve(frame_of(MotorModel(duty_cycle=False), 60), model, "i_mean") is None


def test_energy_matches_the_device_counter_and_the_locked_constants():
    e = session_energy(frame_of(MotorModel(), 4 * CYCLE_S))
    assert e["kwh"] > 0 and abs(e["mismatch_pct"]) < 1 and e["coverage"] == 1
    assert math.isclose(e["egp"], e["kwh"] * 2.55, rel_tol=1e-9)
    assert math.isclose(e["usd"], e["egp"] / 53.0, rel_tol=1e-9)
    assert math.isclose(e["kgco2"], e["kwh"] * 0.411, rel_tol=1e-9)
    assert session_energy(frame_of(MotorModel(), 1)) is None


def test_gaps_in_the_data_are_not_counted_as_energy():
    ts = [0, 1, 2, 100, 101]
    readings = [
        Reading.from_payload({"device_id": "a", "ts": 1e9 + t, "p_w": 1000.0}, rx_ts=0.0)
        for t in ts
    ]
    e = session_energy(Frame.from_readings(readings))
    assert math.isclose(e["kwh"], 8 * 1000 / 3.6e6)  # 1 + 1 + 5 (clipped) + 1 seconds
    assert e["device_kwh"] is None and e["mismatch_pct"] is None
