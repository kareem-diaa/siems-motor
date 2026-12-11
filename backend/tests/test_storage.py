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


def test_state_is_stored_and_an_older_database_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    first = Database(path)
    first.add_session(session())
    tagged = stored(ia=2.0)
    tagged.reading.state = "LOADED"
    first.add_readings([tagged])
    assert first.readings(session_id="s1")[0][1] == "LOADED"
    first._conn.execute("ALTER TABLE readings DROP COLUMN state")  # what a P0 file looks like
    first._conn.commit()
    first.close()
    again = Database(path)
    assert again.readings(session_id="s1")[0][1] is None
    again.close()


def test_range_counts_back_from_the_latest_ts_not_the_wall_clock(db):
    db.add_session(session())
    rows = [stored(ia=float(i)) for i in range(5)]
    for i, row in enumerate(rows):
        row.reading.ts = T + i * 100
    db.add_readings(rows)
    assert [r[2 + 3] for r in db.readings(session_id="s1", range_s=150)] == [3.0, 4.0]
    assert len(db.readings(session_id="s1")) == 5
    assert db.readings(session_id="none", range_s=10) == []
