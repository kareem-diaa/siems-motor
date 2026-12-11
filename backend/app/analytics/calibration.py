"""Calibration: what "running", "loaded" and "idle" mean for THIS motor.

The limits come from the healthy baseline session: its median running current and power. The
nameplate is only the fallback before any baseline exists (`source == "nameplate"`, and the UI
shows it as an unverified input). Nothing here needs the nameplate once a baseline is trained,
so a motor that normally runs at light load is still LOADED when it runs as it normally does.
"""

import math
from dataclasses import asdict, dataclass

import numpy as np

from backend.app.analytics.series import Frame
from backend.app.analytics.state import StateThresholds, StateTracker

MIN_RUN_A = 0.1  # below this the session has no running motor in it (CT noise)
MIN_RUN_SAMPLES = 30
# Provisional "on" while calibrating, relative to the session's own 90th-percentile current.
PROVISIONAL_ON = 0.20
# Readings inside this band around the first estimate are the steady run (inrush and run-down
# are left out of the median).
STEADY_BAND = (0.5, 1.3)

ON_FRAC = 0.25  # of the running current: below this the motor counts as stopped
LOADED_FRAC = 0.80  # at or above this it counts as running as normal
INRUSH_FRAC = 1.30
IDLE_FRAC = 0.4  # CLAUDE.md §4: p_w < idle_frac × baseline loaded power …
IDLE_MIN_S = 20.0  # … for at least this long


@dataclass(frozen=True)
class Calibration:
    """Limits derived from a baseline (or from the nameplate as a fallback)."""

    source: str  # "baseline" | "nameplate"
    i_run_a: float  # median running current
    p_run_w: float | None  # median running active power (None if no power was measured)
    on_frac: float = ON_FRAC
    loaded_frac: float = LOADED_FRAC
    inrush_frac: float = INRUSH_FRAC
    idle_frac: float = IDLE_FRAC
    idle_min_s: float = IDLE_MIN_S
    baseline_session_id: str | None = None

    @property
    def thresholds(self) -> StateThresholds:
        """Motor-state thresholds for the StateTracker."""
        return StateThresholds(
            rated_i=self.i_run_a,
            on_frac=self.on_frac,
            loaded_frac=self.loaded_frac,
            inrush_frac=self.inrush_frac,
        )

    @property
    def on_a(self) -> float:
        """Mean phase current above which the motor counts as running."""
        return self.on_frac * self.i_run_a

    @property
    def idle_limit_w(self) -> float | None:
        """Active power below which a running motor counts as idle."""
        return None if self.p_run_w is None else self.idle_frac * self.p_run_w

    def to_dict(self) -> dict:
        """JSON-ready, for the model card."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Calibration":
        """Inverse of to_dict."""
        return cls(**data)


def from_baseline(frame: Frame, session_id: str | None = None) -> Calibration | None:
    """Calibrate from a healthy session. None when the motor never ran steadily in it."""
    current, power = frame.cols["i_mean"], frame.cols["p_w"]
    finite = current[~np.isnan(current)]
    if len(finite) < MIN_RUN_SAMPLES:
        return None
    peak = float(np.percentile(finite, 90))
    if peak < MIN_RUN_A:
        return None
    on = ~np.isnan(current) & (current >= PROVISIONAL_ON * peak)
    if on.sum() < MIN_RUN_SAMPLES:
        return None
    first = float(np.median(current[on]))
    lo, hi = STEADY_BAND
    steady = on & (current >= lo * first) & (current <= hi * first)
    if steady.sum() < MIN_RUN_SAMPLES:
        return None
    watts = power[steady][~np.isnan(power[steady])]
    return Calibration(
        source="baseline",
        i_run_a=float(np.median(current[steady])),
        p_run_w=float(np.median(watts)) if len(watts) else None,
        baseline_session_id=session_id,
    )


def from_nameplate(
    rated_i: float, rated_v_ll: float, rated_pf: float, *, unverified: bool = True
) -> Calibration:
    """Fallback before any baseline: the nameplate current and the rated input power.

    `unverified` documents that a hand-typed nameplate is never a claim (CLAUDE.md §2 rule 7);
    the UI reads `source == "nameplate"` and shows "Unverified input".
    """
    del unverified  # the source name already says it
    p_rated = math.sqrt(3) * rated_v_ll * rated_i * rated_pf
    # With the nameplate, "running" starts at 10 % of the rated current, as in P1.
    return Calibration(source="nameplate", i_run_a=rated_i, p_run_w=p_rated, on_frac=0.10)


def retag(frame: Frame, cal: Calibration) -> Frame:
    """The same frame with its motor-state column recomputed from the calibration.

    Stored sessions keep whatever tag they were recorded with (nameplate thresholds at the
    time); training and analysis re-derive it so a baseline is judged on its own terms.
    """
    tracker = StateTracker(cal.thresholds)
    state = np.empty(len(frame), dtype=object)
    for i, (ts, amps) in enumerate(zip(frame.ts, frame.cols["i_mean"])):
        state[i] = None if math.isnan(amps) else tracker.update_current(float(ts), float(amps)).value
    return Frame(frame.ts, state, frame.cols)
