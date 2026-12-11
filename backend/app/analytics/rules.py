"""Threshold alerts: phase imbalance, over-temperature, sensor dropout.

P2 adds idle running and the model-based alerts. An alert opens after `debounce` readings in a
row over the limit and closes after `debounce` readings in a row back inside it.
"""

import uuid
from dataclasses import dataclass

from backend.app.claims import Claim
from backend.app.schema import Alert, MotorState, Reading

WATCHED = ("va", "vb", "vc", "ia", "ib", "ic", "p_w", "freq", "rpm", "vib_rms", "temp_c")


@dataclass(frozen=True)
class RuleThresholds:
    """Limits. TODO(VERIFY): over_temp_c depends on the motor's insulation class."""

    imbalance_pct: float = 5.0
    imbalance_critical_pct: float = 10.0
    over_temp_c: float = 75.0
    debounce: int = 3


class _Track:
    def __init__(self) -> None:
        self.alert: Alert | None = None
        self.hits = self.misses = 0
        self.peak = 0.0
        self.last_hit = 0.0


class RuleEngine:
    """Feed it every reading in order; it returns the alerts that opened or closed."""

    def __init__(self, thresholds: RuleThresholds | None = None) -> None:
        self.t = thresholds or RuleThresholds()
        self._tracks: dict[str, _Track] = {}
        self._seen: set[str] = set()  # fields that have ever had a value

    def update(
        self, reading: Reading, derived: dict, claim: Claim, session_id: str | None
    ) -> list[Alert]:
        """Check one reading."""
        changed: list[Alert] = []
        ctx = (reading, claim, session_id, changed)
        running = reading.state in (MotorState.LOADED, MotorState.LIGHT)
        imbalance = derived.get("imbalance_pct")
        over = running and imbalance is not None and imbalance > self.t.imbalance_pct
        self._step("imbalance", over, imbalance or 0.0, *ctx)
        temp = reading.temp_c
        hot = temp is not None and temp > self.t.over_temp_c
        self._step("over_temperature", hot, temp or 0.0, *ctx)
        for field in WATCHED:
            value = getattr(reading, field)
            if value is not None:
                self._seen.add(field)
            if field in self._seen:
                self._step(f"sensor_dropout:{field}", value is None, 0.0, *ctx)
        return changed

    def _step(self, key, hit, value, reading, claim, session_id, changed) -> None:
        track = self._tracks.setdefault(key, _Track())
        if hit:
            track.hits, track.misses = track.hits + 1, 0
            track.peak, track.last_hit = max(track.peak, value), reading.ts
        else:
            track.hits, track.misses = 0, track.misses + 1
            if track.alert is None:
                track.peak = 0.0
        if track.alert is None and track.hits >= self.t.debounce:
            track.alert = self._open(key, track, reading, claim, session_id)
            changed.append(track.alert)
        elif track.alert is not None and track.misses >= self.t.debounce:
            duration = track.last_hit - track.alert.started
            track.alert.ended = track.last_hit
            track.alert.explanation = f"{self._text(key, track.peak)} Lasted {duration:.0f} s."
            changed.append(track.alert)
            track.alert, track.peak = None, 0.0

    def _open(self, key, track, reading, claim, session_id) -> Alert:
        kind = key.split(":")[0]
        if kind == "imbalance":
            critical = track.peak > self.t.imbalance_critical_pct
            severity = "critical" if critical else "warning"
        else:
            severity = "critical" if kind == "over_temperature" else "warning"
        return Alert(
            id=uuid.uuid4().hex[:8],
            session_id=session_id,
            type=kind,
            severity=severity,
            started=reading.ts,
            explanation=self._text(key, track.peak),
            claim=claim,
        )

    def _text(self, key: str, peak: float) -> str:
        kind, _, field = key.partition(":")
        if kind == "imbalance":
            return (
                f"Current imbalance {peak:.1f} % between the phases (limit "
                f"{self.t.imbalance_pct:.0f} %). Consistent with a phase or supply imbalance."
            )
        if kind == "over_temperature":
            return f"Motor temperature {peak:.1f} °C (limit {self.t.over_temp_c:.0f} °C)."
        return f"{field} is missing from the data stream and is shown as — until it returns."
