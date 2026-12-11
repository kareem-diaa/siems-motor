"""Alerts: phase imbalance, over-temperature, sensor dropout, idle running, health drop.

A threshold alert opens after `debounce` readings in a row over the limit and closes after
`debounce` readings in a row back inside it. The health alert uses the same rule on health
windows (3 in a row in the Alert band). Idle running opens after `idle_min_s` seconds of
running below the calibrated power limit (analytics/calibration.py).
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


IDLE_PERCENT = 40.0


class _Idle:
    def __init__(self) -> None:
        self.since: float | None = None
        self.last = 0.0
        self.wh = 0.0
        self.peak_w = 0.0
        self.misses = 0
        self.alert: Alert | None = None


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
        self._idle = _Idle()
        self._idle_limit_w: float | None = None
        self._idle_min_s = 20.0
        self._notes: dict[str, str] = {}  # extra text for the next alert of a kind

    def set_calibration(self, idle_limit_w: float | None, idle_min_s: float) -> None:
        """Idle limits from the calibration. None disables idle detection (no power reference)."""
        self._idle_limit_w, self._idle_min_s = idle_limit_w, idle_min_s

    def update(
        self, reading: Reading, derived: dict, claim: Claim, session_id: str | None
    ) -> list[Alert]:
        """Check one reading."""
        changed: list[Alert] = []
        ctx = (reading.ts, claim, session_id, changed)
        running = reading.state in (MotorState.LOADED, MotorState.LIGHT)
        imbalance = derived.get("imbalance_pct")
        over = running and imbalance is not None and imbalance > self.t.imbalance_pct
        self._step("imbalance", over, imbalance or 0.0, *ctx)
        temp = reading.temp_c
        hot = temp is not None and temp > self.t.over_temp_c
        self._step("over_temperature", hot, temp or 0.0, *ctx)
        self._idle_step(reading, claim, session_id, changed)
        for field in WATCHED:
            value = getattr(reading, field)
            if value is not None:
                self._seen.add(field)
            if field in self._seen:
                self._step(f"sensor_dropout:{field}", value is None, 0.0, *ctx)
        return changed

    def update_health(self, result: dict, claim: Claim, session_id: str | None) -> list[Alert]:
        """Check one health window (a message from HealthEngine). Needs 3 Alert windows in a row."""
        changed: list[Alert] = []
        if result["status"] != "ok":
            return changed  # no honest score: neither opens nor closes the alert
        drop = 100.0 - result["score"]  # peak = the deepest drop
        top = "; ".join(c["text"] for c in result["contributors"] if c["significant"])
        self._notes["health_drop"] = f" Main contributors: {top}." if top else ""
        self._step("health_drop", result["band"] == "Alert", drop, result["ts"], claim, session_id, changed)
        return changed

    def _idle_step(self, reading: Reading, claim: Claim, session_id: str | None, changed: list) -> None:
        """Idle running: motor on and p_w below the limit for `idle_min_s`."""
        idle, limit = self._idle, self._idle_limit_w
        running = reading.state in (MotorState.LOADED, MotorState.LIGHT)
        low = limit is not None and running and reading.p_w is not None and reading.p_w < limit
        if low:
            idle.misses = 0
            if idle.since is None:
                idle.since, idle.last, idle.wh = reading.ts, reading.ts, 0.0
            else:
                idle.wh += reading.p_w * (reading.ts - idle.last) / 3600.0
                idle.last = reading.ts
            idle.peak_w = max(idle.peak_w, reading.p_w)
            if idle.alert is None and reading.ts - idle.since >= self._idle_min_s:
                idle.alert = Alert(
                    id=uuid.uuid4().hex[:8], session_id=session_id, type="idle_running",
                    severity="warning", started=idle.since, claim=claim,
                    explanation=self._idle_text(idle, limit),
                )
                changed.append(idle.alert)
        elif idle.since is not None:
            idle.misses += 1
            if idle.misses >= self.t.debounce:
                if idle.alert is not None:
                    idle.alert.ended = idle.last
                    idle.alert.explanation = (
                        f"{self._idle_text(idle, limit)} Lasted {idle.last - idle.since:.0f} s."
                    )
                    changed.append(idle.alert)
                idle.alert, idle.since = None, None

    @staticmethod
    def _idle_text(idle: "_Idle", limit: float | None) -> str:
        kwh = idle.wh / 1000.0
        return (
            f"Motor running below {limit:.0f} W (up to {idle.peak_w:.0f} W), which is under "
            f"{IDLE_PERCENT:.0f} % of its normal loaded power. Consistent with idle running: "
            f"{kwh:.3f} kWh used so far while not doing useful work."
        )

    def _step(self, key, hit, value, ts, claim, session_id, changed) -> None:
        track = self._tracks.setdefault(key, _Track())
        if hit:
            track.hits, track.misses = track.hits + 1, 0
            track.peak, track.last_hit = max(track.peak, value), ts
        else:
            track.hits, track.misses = 0, track.misses + 1
            if track.alert is None:
                track.peak = 0.0
        if track.alert is None and track.hits >= self.t.debounce:
            track.alert = self._open(key, track, ts, claim, session_id)
            changed.append(track.alert)
        elif track.alert is not None and track.misses >= self.t.debounce:
            duration = track.last_hit - track.alert.started
            track.alert.ended = track.last_hit
            track.alert.explanation = f"{self._text(key, track.peak)} Lasted {duration:.0f} s."
            changed.append(track.alert)
            track.alert, track.peak = None, 0.0

    def _open(self, key, track, ts, claim, session_id) -> Alert:
        kind = key.split(":")[0]
        if kind == "imbalance":
            critical = track.peak > self.t.imbalance_critical_pct
            severity = "critical" if critical else "warning"
        elif kind == "health_drop":
            severity = "critical" if track.peak > 70 else "warning"
        else:
            severity = "critical" if kind == "over_temperature" else "warning"
        return Alert(
            id=uuid.uuid4().hex[:8],
            session_id=session_id,
            type=kind,
            severity=severity,
            started=ts,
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
        if kind == "health_drop":
            return (
                f"Health score fell to {100 - peak:.0f} / 100 (Alert band is below 50) for "
                f"3 windows in a row.{self._notes.get('health_drop', '')}"
            )
        return f"{field} is missing from the data stream and is shown as — until it returns."
