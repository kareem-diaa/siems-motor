"""SQLite storage and CSV export."""

import csv
import io

import pytest

from backend.app.claims import Claim, SourceKind
from backend.app.schema import Reading, Session
from backend.app.storage.db import Database, StoredReading
from backend.app.storage.export import session_csv

T = 1_800_000_000.0


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def session(session_id="s1", started=T) -> Session:
    return Session(
        id=session_id,
        name="Réel, \"quoted\"",
        device_id="sim-1",
        source=SourceKind.SIMULATOR,
        claim=Claim.SIMULATED,
        started=started,
    )


def stored(session_id="s1", **fields) -> StoredReading:
    reading = Reading.from_payload({"device_id": "sim-1", "ts": T, **fields}, rx_ts=T + 1)
    return StoredReading(
        reading=reading,
        source=SourceKind.SIMULATOR,
        claim=Claim.SIMULATED,
        session_id=session_id,
    )


def test_session_round_trip_counts_only_its_own_readings(db):
    db.add_session(session())
    db.add_readings([stored(ia=1.0), stored(ia=2.0), stored(session_id=None, ia=3.0)])
    db.end_session("s1", T + 10)
    loaded = db.get_session("s1")
    assert loaded == session().model_copy(update={"ended": T + 10, "readings": 2})
    assert db.list_sessions() == [loaded]
    assert db.get_session("nope") is None


def test_csv_header_and_missing_values(db):
    db.add_session(session())
    db.add_readings([stored(ia=2.5, rpm=0.0, unknown_key=7), stored(ia=2.6)])
    text = session_csv(db, "s1")
    assert text.splitlines()[0] == (
        "device_id,ts,va,vb,vc,ia,ib,ic,p_w,pf,freq,energy_kwh,rpm,vib_rms,temp_c,temp_amb_c,"
        "seq,fw,source,claim,session_id,rx_ts"
    )
    first, second = csv.DictReader(io.StringIO(text))
    assert first["ia"] == "2.5" and first["claim"] == "Simulated" and first["source"] == "simulator"
    assert first["rpm"] == "0.0"  # a real zero stays a zero
    assert second["rpm"] == "" and second["pf"] == ""  # missing stays empty, never 0


def test_interrupted_session_is_closed_on_restart(tmp_path):
    first = Database(tmp_path / "a.db")
    first.add_session(session())
    first.add_readings([stored()])
    first.close()
    again = Database(tmp_path / "a.db")
    assert again.get_session("s1").ended == T + 1
    again.close()
