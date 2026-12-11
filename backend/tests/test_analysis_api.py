"""The analysis endpoints, on sessions seeded straight into the database."""

import math

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.sources.faults import Fault
from backend.app.sources.simulator import CYCLE_S, MotorModel
from backend.tests.helpers import seed


@pytest.fixture
def client(tmp_path):
    settings = Settings(_env_file=None, source="simulator", db_path=tmp_path / "t.db", sim_speed=1)
    with TestClient(create_app(settings)) as c:
        db = c.app.state.runtime.db
        seed(db, "base", MotorModel(seed=1), 8 * CYCLE_S)
        seed(db, "good", MotorModel(seed=7), 5 * CYCLE_S)
        sick = MotorModel(seed=7)
        sick.inject(Fault(type="bearing_friction", severity=0.8, ramp_s=20))
        seed(db, "bad", sick, 5 * CYCLE_S, condition="faulty")
        seed(db, "tiny", MotorModel(seed=1), 20)
        yield c


def overlay(client, scope, signal="vib_rms", baseline="base"):
    params = {"signal": signal, "baseline": baseline, "scope": scope}
    return client.get("/api/overlay", params=params)


def test_overlay_flags_the_faulty_session_only(client):
    good = overlay(client, "good").json()
    assert good["deviations"] == [] and good["baseline"]["kind"] == "cycle"
    assert good["claim"] == "Simulated"
    bad = overlay(client, "bad").json()
    assert bad["deviations"][0]["direction"] == "above" and bad["deviations"][0]["pct"] > 100
    assert len(bad["live"]["x"]) == len(bad["live"]["y"]) == len(bad["band"]["hi"]) == CYCLE_S


def test_overlay_errors_are_clear(client):
    assert client.get("/api/overlay").json()["baseline"] is None
    assert "too short" in overlay(client, "good", baseline="tiny").json()["detail"]
    assert overlay(client, "good", baseline="nope").status_code == 404
    assert overlay(client, "good", signal="va").status_code == 422
    assert overlay(client, "live").status_code == 200  # live run: no start yet, but no error


def test_series_range_counts_back_from_the_latest_ts(client):
    params = {"scope": "base", "range_s": 60, "signals": "i_mean,imbalance_pct,temp_rise"}
    body = client.get("/api/series", params=params).json()
    assert body["claim"] == "Simulated" and body["n_raw"] == 61
    assert body["x"][0] == -60 and body["x"][-1] == 0
    assert set(body["series"]) == {"i_mean", "imbalance_pct", "temp_rise"}
    assert len(body["state"]) == 61
    assert client.get("/api/series", params={"signals": "nope"}).status_code == 422
    assert client.get("/api/series", params={"scope": "nope"}).status_code == 404


def test_no_data_means_no_claim(client):
    body = client.get("/api/series", params={"scope": "live"}).json()
    if body["n_raw"] == 0:  # the live run may already have a first reading
        assert body["claim"] is None
    runtime = client.app.state.runtime
    runtime.db.add_session(
        runtime.db.get_session("tiny").model_copy(update={"id": "empty", "readings": 0})
    )
    empty = client.get("/api/series", params={"scope": "empty"}).json()
    assert empty["claim"] is None and empty["x"] == [] and empty["t_end"] is None


def test_energy_endpoint_uses_the_locked_constants(client):
    e = client.get("/api/energy", params={"scope": "base"}).json()["energy"]
    assert math.isclose(e["egp"], e["kwh"] * 2.55, rel_tol=1e-9)
    assert math.isclose(e["kgco2"], e["kwh"] * 0.411, rel_tol=1e-9)
    assert abs(e["mismatch_pct"]) < 1


def test_compare_shows_the_bearing_fault(client):
    body = client.get("/api/compare", params={"a": "good", "b": "bad"}).json()
    rows = {r["feature"]: r for r in body["rows"]}
    assert rows["vib_rms"]["pct"] > 100 and rows["i_mean"]["pct"] > 0
    assert body["claim"] == "Simulated" and body["b"]["session"]["condition"] == "faulty"


def test_factory_case_is_computed_from_the_constants(client):
    body = client.get("/api/factory-case").json()
    base = next(s for s in body["scenarios"] if s["name"] == "base")
    assert round(base["kwh_yr"]) == 23_100 and round(base["egp_yr"]) == 58_905
    assert round(base["usd_yr"]) == 1_111 and round(base["tco2_yr"], 2) == 9.49
    assert round(body["baseline"]["egp_yr"]) == 589_050
    assert round(body["baseline"]["tco2_yr"], 1) == 94.9
    assert [f["case"] for f in body["finance"]][0] == "base"
