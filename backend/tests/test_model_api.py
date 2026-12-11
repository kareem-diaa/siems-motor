"""Train, read and use the health model through the API."""

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.sources.faults import Fault
from backend.app.sources.simulator import MotorModel
from backend.tests.helpers import seed


@pytest.fixture
def client(tmp_path):
    settings = Settings(_env_file=None, source="simulator", db_path=tmp_path / "t.db", sim_speed=1)
    with TestClient(create_app(settings)) as c:
        db = c.app.state.runtime.db
        seed(db, "base", MotorModel(seed=1, duty_cycle=False), 600)
        sick = MotorModel(seed=1, duty_cycle=False)
        sick.inject(Fault(type="bearing_friction", severity=1, ramp_s=0))
        seed(db, "bad", sick, 600, condition="faulty")
        seed(db, "short", MotorModel(seed=1), 40)
        yield c


def test_no_model_says_train_baseline(client):
    info = client.get("/api/model").json()
    assert info["trained"] is False and info["calibration"]["unverified"] is True
    assert info["calibration"]["source"] == "nameplate"
    live = client.get("/api/health/live").json()
    assert live["status"] == "no_model" and live["score"] is None
    assert "Train baseline" in live["message"]


def test_train_replaces_the_nameplate_with_the_baseline_calibration(client, tmp_path):
    response = client.post("/api/model/train", json={"session_id": "base"})
    assert response.status_code == 201
    info = response.json()
    assert info["trained"] and info["card"]["baseline_session_id"] == "base"
    assert info["card"]["baseline_claim"] == "Simulated"
    assert info["calibration"]["source"] == "baseline" and not info["calibration"]["unverified"]
    assert info["calibration"]["baseline_session_id"] == "base"
    saved = list((tmp_path / "models").glob("*.joblib")) + list((tmp_path / "models").glob("*.json"))
    assert {p.suffix for p in saved} == {".joblib", ".json"}
    assert client.get("/api/health/live").json()["status"] == "warming_up"


def test_a_saved_model_is_used_again_after_a_restart(client, tmp_path):
    client.post("/api/model/train", json={"session_id": "base"})
    settings = Settings(_env_file=None, source="simulator", db_path=tmp_path / "t.db", sim_speed=1)
    with TestClient(create_app(settings)) as again:
        info = again.get("/api/model").json()
        assert info["trained"] and info["calibration"]["source"] == "baseline"


def test_bad_baselines_are_refused_with_the_reason(client):
    faulty = client.post("/api/model/train", json={"session_id": "bad"})
    assert faulty.status_code == 422 and "marked healthy" in faulty.json()["detail"]
    short = client.post("/api/model/train", json={"session_id": "short"})
    assert short.status_code == 422 and "steady" in short.json()["detail"]
    assert client.post("/api/model/train", json={"session_id": "nope"}).status_code == 404
    assert client.get("/api/model").json()["trained"] is False


def test_session_energy_endpoint_has_idle_and_a_projection_labelled_projected(client):
    client.post("/api/model/train", json={"session_id": "base"})
    data = client.get("/api/energy/session/base").json()
    energy = data["energy"]
    assert data["claim"] == "Simulated" and energy["idle"]["kwh"] == 0
    assert energy["projection"]["hours_per_year"] == 6000
    assert data["calibration"] == {"source": "baseline", "unverified": False}
    assert client.get("/api/energy/session/nope").status_code == 404
