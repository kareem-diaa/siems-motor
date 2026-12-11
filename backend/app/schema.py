"""Message schema v1 (CLAUDE.md §5, docs/SCHEMA.md) and the stored record models."""

import json
import logging
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.claims import Claim, SourceKind

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MAX_LINE_BYTES = 512
UPTIME_LIMIT_S = 1e9  # a smaller ts is device uptime, not a Unix time

# Order matters: it is the order of the JSON example, the database columns and the CSV header.
MEASUREMENT_FIELDS = (
    "va",
    "vb",
    "vc",
    "ia",
    "ib",
    "ic",
    "p_w",
    "pf",
    "freq",
    "energy_kwh",
    "rpm",
    "vib_rms",
    "temp_c",
    "temp_amb_c",
)
SCHEMA_FIELDS = ("device_id", "ts", *MEASUREMENT_FIELDS, "seq", "fw")

NonNegative = Field(default=None, ge=0)


class MotorState(StrEnum):
    """Derived by the backend from the currents (analytics/state.py). Not part of schema v1."""

    STOPPED = "STOPPED"
    STARTING = "STARTING"
    LOADED = "LOADED"
    LIGHT = "LIGHT"


class Reading(BaseModel):
    """One validated message: the schema v1 fields plus what the backend adds."""

    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)

    device_id: str = Field(min_length=1)
    ts: float = Field(ge=0)
    va: float | None = NonNegative
    vb: float | None = NonNegative
    vc: float | None = NonNegative
    ia: float | None = NonNegative
    ib: float | None = NonNegative
    ic: float | None = NonNegative
    p_w: float | None = NonNegative
    pf: float | None = Field(default=None, ge=0, le=1)
    freq: float | None = NonNegative
    energy_kwh: float | None = NonNegative
    rpm: float | None = NonNegative
    vib_rms: float | None = NonNegative
    temp_c: float | None = None
    temp_amb_c: float | None = None
    seq: int | None = NonNegative
    fw: str | None = None

    # Added by the backend, never read from the device
    rx_ts: float
    ts_source: Literal["device", "rx"]
    state: MotorState | None = None
    extras: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: dict[str, Any], rx_ts: float) -> "Reading":
        """Validate a device message. Unknown keys go to `extras`. Raises ValueError if bad."""
        known = {k: v for k, v in payload.items() if k in SCHEMA_FIELDS}
        extras = {k: v for k, v in payload.items() if k not in SCHEMA_FIELDS}
        if extras:
            log.warning("unknown keys stored in extras: %s", sorted(extras))
        reading = cls(**known, rx_ts=rx_ts, ts_source="device", extras=extras)
        if reading.ts < UPTIME_LIMIT_S:
            reading.ts = rx_ts
            reading.ts_source = "rx"
        return reading

    @classmethod
    def from_line(cls, line: str | bytes, rx_ts: float) -> "Reading":
        """Parse and validate one JSON line. Raises ValueError if it is not valid schema v1."""
        raw = line.encode() if isinstance(line, str) else line
        if len(raw) > MAX_LINE_BYTES:
            raise ValueError(f"line is {len(raw)} bytes, limit is {MAX_LINE_BYTES}")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("line is not a JSON object")
        return cls.from_payload(payload, rx_ts)

    def to_message(self) -> dict[str, Any]:
        """Schema v1 fields only, with missing fields omitted."""
        return self.model_dump(include=set(SCHEMA_FIELDS), exclude_none=True)


class SessionStart(BaseModel):
    """Session form filled in by the operator."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    condition: Literal["healthy", "faulty", "unspecified"] = "unspecified"
    load_desc: str = Field(default="", max_length=500)
    operator: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=2000)
    real_test: bool = False


class Session(SessionStart):
    """A recorded session. `started` and `ended` are laptop time (Unix s)."""

    id: str
    device_id: str | None
    source: SourceKind
    claim: Claim | None
    started: float
    ended: float | None = None
    readings: int = 0


class Alert(BaseModel):
    """A flagged condition (filled in by the P2 rules)."""

    id: str
    session_id: str | None
    type: str
    severity: Literal["info", "warning", "critical"]
    started: float
    ended: float | None = None
    explanation: str
    claim: Claim
    acknowledged: bool = False
