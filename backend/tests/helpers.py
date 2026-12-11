"""Shared test helpers."""

from backend.app.analytics.series import Frame
from backend.app.analytics.state import StateThresholds, StateTracker
from backend.app.schema import Reading
from backend.app.sources.simulator import LAB_MOTOR, MotorModel


def tagged(model: MotorModel, seconds: int) -> list[Reading]:
    """Readings from the simulator with their motor state, as the runtime would tag them."""
    tracker = StateTracker(StateThresholds(rated_i=LAB_MOTOR.rated_i))
    out = []
    for _ in range(seconds):
        reading = Reading.from_payload(model.step(), rx_ts=0.0)
        reading.state = tracker.update(reading)
        out.append(reading)
    return out


def frame_of(model: MotorModel, seconds: int) -> Frame:
    return Frame.from_readings(tagged(model, seconds))


def seed(db, session_id: str, model: MotorModel, seconds: int, condition: str = "healthy") -> None:
    """Store a simulator run as a finished session (Simulated), as if it had been recorded."""
    from backend.app.claims import Claim, SourceKind
    from backend.app.schema import Session
    from backend.app.storage.db import StoredReading

    db.add_session(
        Session(
            id=session_id,
            name=session_id,
            condition=condition,
            device_id="sim-1",
            source=SourceKind.SIMULATOR,
            claim=Claim.SIMULATED,
            started=1.0,
        )
    )
    rows = [
        StoredReading(
            reading=r, source=SourceKind.SIMULATOR, claim=Claim.SIMULATED, session_id=session_id
        )
        for r in tagged(model, seconds)
    ]
    db.add_readings(rows)
    db.end_session(session_id, 2.0)
