"""Isolation Forest health score, contributors and hints."""

import numpy as np
import pytest

from backend.app.analytics import health as h
from backend.app.analytics.calibration import Calibration
from backend.app.analytics.series import Frame
from backend.app.analytics.state import StateTracker
from backend.app.schema import Reading
from backend.app.sources.faults import Fault, FaultType
from backend.app.sources.simulator import MotorModel


def readings(seed: int, seconds: int, *, duty_cycle=False, fault=None, at=0) -> list[Reading]:
    model = MotorModel(seed=seed, duty_cycle=duty_cycle)
    out = []
    for i in range(seconds):
        if fault is not None and i == at:
            model.inject(fault)
        out.append(Reading.from_payload(model.step(), rx_ts=0.0))
    return out


def tag(items: list[Reading], thresholds) -> list[Reading]:
    tracker = StateTracker(thresholds)
    for r in items:
        r.state = tracker.update(r)
    return items


@pytest.fixture(scope="module")
def model() -> h.HealthModel:
    from backend.app.sources.simulator import LAB_MOTOR
    from backend.app.analytics.state import StateThresholds

    base = tag(readings(42, 900), StateThresholds(rated_i=LAB_MOTOR.rated_i))
    return h.train(Frame.from_readings(base), profile="t", session_id="s", claim="Simulated")


def run(model, items) -> list[dict]:
    engine = h.HealthEngine()
    engine.set_model(model)
    tag(items, model.calibration.thresholds)
    return [r for r in map(engine.update, items) if r]


def test_bands():
    assert [h.band_of(s) for s in (100, 80, 79.9, 50, 49.9, 0)] == [
        "Healthy", "Healthy", "Watch", "Watch", "Alert", "Alert"]


def test_healthy_run_scores_high(model):
    scores = [r["score"] for r in run(model, readings(7, 400)) if r["score"] is not None]
    assert len(scores) > 50 and np.median(scores) >= 85


def test_bearing_fault_drops_the_score_and_vibration_leads(model):
    fault = Fault(type=FaultType.BEARING_FRICTION, severity=0.7, ramp_s=20)
    out = run(model, readings(7, 600, fault=fault, at=300))
    final = [r for r in out if r["ts"] > out[0]["ts"] + 450 and r["score"] is not None]
    assert np.median([r["score"] for r in final]) <= 50
    last = final[-1]
    assert "vib_rms_mean" in [c["feature"] for c in last["contributors"]]
    assert last["contributors"][0]["text"].startswith("Vibration RMS +")
    assert "consistent with bearing friction" in last["contributors"][0]["text"]
    assert any(x["type"] == "bearing_friction" and "Consistent with" in x["text"] for x in last["hints"])


def test_imbalance_hint_and_contributor(model):
    fault = Fault(type=FaultType.PHASE_IMBALANCE, severity=0.8, ramp_s=5)
    out = run(model, readings(7, 400, fault=fault, at=100))
    last = out[-1]
    assert last["score"] < 50
    assert any(x["type"] == "phase_imbalance" for x in last["hints"])
    assert "imbalance_pct" in [c["feature"] for c in last["contributors"]]


def test_idle_hint_uses_the_calibrated_power_limit(model):
    fault = Fault(type=FaultType.IDLE_RUNNING, severity=1, ramp_s=0)
    out = run(model, readings(7, 200, fault=fault, at=0))
    assert any(x["type"] == "idle_running" for x in out[-1]["hints"])


def test_stopped_motor_gives_no_score_and_says_why(model):
    items = readings(7, 100)
    for r in items[40:]:
        r.ia = r.ib = r.ic = 0.0
    out = run(model, items)
    assert out[-1]["score"] is None and out[-1]["status"] == "not_steady"
    assert out[-1]["band"] is None


def test_missing_model_feature_gives_status_not_a_made_up_score(model):
    items = readings(7, 120)
    for r in items:
        r.vib_rms = None  # the vibration sensor died
    out = run(model, items)
    assert out[-1]["status"] == "incomplete" and out[-1]["score"] is None


def test_single_phase_model_trains_on_available_features_only():
    from backend.app.analytics.state import StateThresholds

    items = readings(42, 600)
    for r in items:
        r.ib = r.ic = r.vb = r.vc = None
    tag(items, StateThresholds(rated_i=2.5))
    small = h.train(Frame.from_readings(items), profile="one", session_id=None, claim="Simulated")
    assert "i_rms_b" not in small.features and "imbalance_pct" not in small.features
    assert {"i_rms_a", "vib_rms_mean", "p_per_rpm"} <= set(small.features)


def test_training_refuses_a_baseline_that_is_too_short_or_dead():
    with pytest.raises(h.TrainingError, match="steady windows"):
        h.train(Frame.from_readings(tag(readings(1, 80), _nameplate())), profile="x", session_id=None, claim=None)
    dead = readings(1, 100)
    for r in dead:
        r.ia = r.ib = r.ic = 0.0
    with pytest.raises(h.TrainingError, match="no steady running"):
        h.train(Frame.from_readings(tag(dead, _nameplate())), profile="x", session_id=None, claim=None)


def _nameplate():
    from backend.app.analytics.state import StateThresholds

    return StateThresholds(rated_i=2.5)


def test_save_and_load_round_trip_keeps_card_and_calibration(model, tmp_path):
    model_path, card_path = h.save(model, tmp_path)
    again = h.load(model_path)
    assert again.features == model.features and again.calibration == model.calibration
    assert again.card["calibration"]["source"] == "baseline" and card_path.exists()
    row = model.vector({k: model.card["stats"][k]["median"] for k in model.features})
    assert again.raw_health(row)[0] == pytest.approx(model.raw_health(row)[0])


def test_model_is_deterministic(model):
    from backend.app.analytics.state import StateThresholds

    base = tag(readings(42, 900), StateThresholds(rated_i=2.5))
    twin = h.train(Frame.from_readings(base), profile="t", session_id="s", claim="Simulated")
    assert twin.card["score_median"] == pytest.approx(model.card["score_median"])
    assert Calibration.from_dict(twin.card["calibration"]).i_run_a == pytest.approx(model.calibration.i_run_a)
