"""The API end to end, on the real app with a temporary database."""

import csv
import io

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = Settings(_env_file=None, source="simulator", db_path=tmp_path / "t.db", sim_speed=60)
    with TestClient(create_app(settings)) as c:
        yield c


def receive(client, count):
    """The next `count` readings from the WebSocket."""
    with client.websocket_connect("/ws/live") as ws:
        return [ws.receive_json() for _ in range(count)]


def test_stream_is_labelled_simulated(client):
    messages = receive(client, 5)
    assert all(m["claim"] == "Simulated" and m["source"] == "simulator" for m in messages)
    ts = [m["reading"]["ts"] for m in messages]
    assert [b - a for a, b in zip(ts, ts[1:])] == [1, 1, 1, 1]


def test_health_and_latest(client):
    receive(client, 1)
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["accepted"] >= 1 and health["rejected"] == 0
    assert health["simulator"]["profile"]["verified"] is False
    assert client.get("/api/live/latest").json()["claim"] == "Simulated"


def test_fault_is_visible_in_the_stream_and_can_be_cleared(client):
    body = {"type": "sensor_dropout", "severity": 1, "ramp_s": 0, "fields": ["rpm"]}
    assert client.post("/api/sim/fault", json=body).json()[0]["type"] == "sensor_dropout"
    assert "rpm" not in receive(client, 1)[0]["reading"]
    assert client.delete("/api/sim/fault").json() == []
    assert "rpm" in receive(client, 1)[0]["reading"]


def test_bad_requests_are_rejected(client):
    assert client.post("/api/sim/fault", json={"type": "x", "severity": 1}).status_code == 422
    assert client.post("/api/sim/speed", json={"speed": 7}).status_code == 422
    assert client.get("/api/sessions/nope/export.csv").status_code == 404
    assert client.post("/api/sessions/stop").status_code == 409


def test_session_records_and_exports_only_its_own_readings(client):
    receive(client, 3)
    # ticking "real test" must not turn simulator data into Measured
    form = {"name": "run 1", "condition": "healthy", "real_test": True}
    session = client.post("/api/sessions/start", json=form).json()
    assert session["claim"] == "Simulated"
    assert client.post("/api/sessions/start", json=form).status_code == 409
    receive(client, 5)
    stopped = client.post("/api/sessions/stop").json()
    receive(client, 3)

    assert stopped["ended"] >= stopped["started"] and stopped["readings"] >= 5
    response = client.get(f"/api/sessions/{session['id']}/export.csv")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert response.headers["content-type"].startswith("text/csv")
    assert len(rows) == stopped["readings"] == client.get("/api/sessions").json()[0]["readings"]
    assert {r["claim"] for r in rows} == {"Simulated"}
    seq = [int(r["seq"]) for r in rows]
    assert seq == list(range(seq[0], seq[0] + len(seq)))  # nothing lost or reordered


def test_no_page_that_needs_a_cdn(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404


def test_unbuilt_source_fails_loudly():
    with pytest.raises(RuntimeError, match="not built yet"):
        create_app(Settings(_env_file=None, source="mqtt"))  # P4
    with pytest.raises(ValidationError):
        Settings(_env_file=None, source="nonsense")
