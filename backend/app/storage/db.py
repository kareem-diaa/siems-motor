"""SQLite storage in one file. Methods block, so async code calls them with asyncio.to_thread."""

import json
import sqlite3
import threading
from pathlib import Path

from pydantic import BaseModel

from backend.app.claims import Claim, SourceKind
from backend.app.schema import MEASUREMENT_FIELDS, SCHEMA_FIELDS, Alert, Reading, Session

TABLES = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, device_id TEXT,
    source TEXT NOT NULL, claim TEXT,
    condition TEXT NOT NULL, load_desc TEXT NOT NULL, operator TEXT NOT NULL,
    notes TEXT NOT NULL, real_test INTEGER NOT NULL,
    started REAL NOT NULL, ended REAL
);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY,
    device_id TEXT NOT NULL, ts REAL NOT NULL,
    va REAL, vb REAL, vc REAL, ia REAL, ib REAL, ic REAL,
    p_w REAL, pf REAL, freq REAL, energy_kwh REAL, rpm REAL, vib_rms REAL,
    temp_c REAL, temp_amb_c REAL, seq INTEGER, fw TEXT,
    source TEXT NOT NULL, claim TEXT,
    session_id TEXT REFERENCES sessions(id),
    rx_ts REAL NOT NULL, ts_source TEXT NOT NULL, state TEXT, extras TEXT
);
CREATE INDEX IF NOT EXISTS readings_by_session ON readings(session_id, id);
CREATE INDEX IF NOT EXISTS readings_by_rx ON readings(rx_ts);
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id),
    type TEXT NOT NULL, severity TEXT NOT NULL,
    started REAL NOT NULL, ended REAL,
    explanation TEXT NOT NULL, claim TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY, profile TEXT NOT NULL,
    session_id TEXT REFERENCES sessions(id),
    path TEXT NOT NULL, claim TEXT NOT NULL, created REAL NOT NULL, card TEXT NOT NULL
);
"""

EXPORT_COLUMNS = (*SCHEMA_FIELDS, "source", "claim", "session_id", "rx_ts")
READING_COLUMNS = (*EXPORT_COLUMNS, "ts_source", "state", "extras")
SERIES_COLUMNS = ("ts", "state", *MEASUREMENT_FIELDS)
SESSION_QUERY = """
SELECT s.*, (SELECT COUNT(*) FROM readings r WHERE r.session_id = s.id) AS readings
FROM sessions s
"""


class StoredReading(BaseModel):
    """A reading with its provenance: which source, claim and session it belongs to."""

    reading: Reading
    source: SourceKind
    claim: Claim | None
    session_id: str | None

    def row(self) -> tuple:
        """Values in READING_COLUMNS order."""
        r = self.reading
        return (
            *(getattr(r, field) for field in SCHEMA_FIELDS),
            self.source,
            self.claim,
            self.session_id,
            r.rx_ts,
            r.ts_source,
            r.state,
            json.dumps(r.extras) if r.extras else None,
        )


class Database:
    """One connection shared between worker threads, guarded by a lock."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(TABLES)
        self._migrate()
        self._close_interrupted_sessions()

    def close(self) -> None:
        """Close the file."""
        with self._lock:
            self._conn.close()

    def add_readings(self, rows: list[StoredReading]) -> None:
        """Store a batch in one transaction."""
        self.write_batch(rows, [])

    def write_batch(self, rows: list[StoredReading], alerts: list[Alert]) -> None:
        """Store readings and new or changed alerts together, in one transaction."""
        marks = ", ".join("?" for _ in READING_COLUMNS)
        sql = f"INSERT INTO readings ({', '.join(READING_COLUMNS)}) VALUES ({marks})"
        with self._lock, self._conn:
            self._conn.executemany(sql, [row.row() for row in rows])
            self._conn.executemany(
                """INSERT OR REPLACE INTO alerts (id, session_id, type, severity, started, ended,
                       explanation, claim, acknowledged)
                   VALUES (:id, :session_id, :type, :severity, :started, :ended,
                       :explanation, :claim, :acknowledged)""",
                [alert.model_dump() for alert in alerts],
            )

    def readings(
        self,
        *,
        session_id: str | None = None,
        since_rx: float | None = None,
        range_s: float | None = None,
    ) -> list[tuple]:
        """Rows in SERIES_COLUMNS order for one session, or for everything received since
        `since_rx`. `range_s` keeps only the last seconds, counted back from the latest `ts`
        in that selection (never from the wall clock)."""
        where, args = ("session_id = ?", [session_id]) if session_id else ("rx_ts >= ?", [since_rx])
        with self._lock:
            if range_s is not None:
                top = self._conn.execute(f"SELECT MAX(ts) FROM readings WHERE {where}", args)
                latest = top.fetchone()[0]
                if latest is None:
                    return []
                where, args = f"{where} AND ts >= ?", [*args, latest - range_s]
            sql = f"SELECT {', '.join(SERIES_COLUMNS)} FROM readings WHERE {where} ORDER BY id"
            return [tuple(row) for row in self._conn.execute(sql, args)]

    def list_alerts(self, session_id: str) -> list[Alert]:
        """Alerts raised during a session, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM alerts WHERE session_id = ? ORDER BY started", (session_id,)
            ).fetchall()
        return [Alert(**{**dict(row), "acknowledged": bool(row["acknowledged"])}) for row in rows]

    def add_session(self, session: Session) -> None:
        """Store a new session."""
        data = session.model_dump(exclude={"readings"})
        marks = ", ".join(f":{key}" for key in data)
        with self._lock, self._conn:
            self._conn.execute(f"INSERT INTO sessions ({', '.join(data)}) VALUES ({marks})", data)

    def end_session(self, session_id: str, ended: float) -> None:
        """Mark a session as finished."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE sessions SET ended = ? WHERE id = ?", (ended, session_id))

    def list_sessions(self) -> list[Session]:
        """All sessions, newest first."""
        with self._lock:
            rows = self._conn.execute(SESSION_QUERY + " ORDER BY s.started DESC").fetchall()
        return [Session(**dict(row)) for row in rows]

    def get_session(self, session_id: str) -> Session | None:
        """One session, or None."""
        with self._lock:
            row = self._conn.execute(SESSION_QUERY + " WHERE s.id = ?", (session_id,)).fetchone()
        return Session(**dict(row)) if row else None

    def session_rows(self, session_id: str) -> list[tuple]:
        """Readings of a session in EXPORT_COLUMNS order, oldest first."""
        sql = f"SELECT {', '.join(EXPORT_COLUMNS)} FROM readings WHERE session_id = ? ORDER BY id"
        with self._lock:
            return [tuple(row) for row in self._conn.execute(sql, (session_id,))]

    def add_model(self, row: dict) -> None:
        """Register a trained model: id, profile, session_id, path, claim, created, card (JSON)."""
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT OR REPLACE INTO models (id, profile, session_id, path, claim, created, card)
                   VALUES (:id, :profile, :session_id, :path, :claim, :created, :card)""",
                row,
            )

    def latest_model(self, profile: str) -> dict | None:
        """The newest model of a motor profile, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM models WHERE profile = ? ORDER BY created DESC LIMIT 1", (profile,)
            ).fetchone()
        return dict(row) if row else None

    def _migrate(self) -> None:
        """Bring a database made by an earlier phase up to date."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(readings)")}
        if "state" not in columns:  # added in P1
            with self._conn:
                self._conn.execute("ALTER TABLE readings ADD COLUMN state TEXT")

    def _close_interrupted_sessions(self) -> None:
        """A session still open at start-up was cut off: end it at its last reading."""
        with self._lock, self._conn:
            self._conn.execute(
                """UPDATE sessions SET ended = COALESCE(
                       (SELECT MAX(rx_ts) FROM readings WHERE session_id = sessions.id), started)
                   WHERE ended IS NULL"""
            )
