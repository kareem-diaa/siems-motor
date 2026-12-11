"""Motor state tag: STOPPED / STARTING / LOADED / LIGHT, derived from the phase currents.

Not part of schema v1 (devices never send it). P2 computes health only on LOADED windows.
TODO(VERIFY): the thresholds are fractions of the nameplate current; recheck them with the
real lab motor (a motor that normally runs at half load would be tagged LIGHT).
"""

from dataclasses import dataclass

from backend.app.schema import MotorState, Reading


@dataclass(frozen=True)
class StateThresholds:
    """Fractions of the rated current."""

    rated_i: float
    on_frac: float = 0.10  # below this the motor counts as stopped
    loaded_frac: float = 0.80  # at or above this (and running) it counts as loaded
    inrush_frac: float = 1.30  # above this it is starting
    start_window_s: float = 5.0  # a start lasts at least this long


class StateTracker:
    """Tags readings one by one, in time order. Remembers when the motor last switched on."""

    def __init__(self, thresholds: StateThresholds) -> None:
        self.th = thresholds
        self._was_on: bool | None = None  # None until the first reading
        self._on_since: float | None = None

    def update(self, reading: Reading) -> MotorState | None:
        """The state for this reading, or None when it has no current at all."""
        amps = [a for a in (reading.ia, reading.ib, reading.ic) if a is not None]
        if not amps:
            return None
        th, current = self.th, sum(amps) / len(amps)
        if current < th.on_frac * th.rated_i:
            self._was_on, self._on_since = False, None
            return MotorState.STOPPED
        inrush = current > th.inrush_frac * th.rated_i
        # A switch-on is seen as off → on. The very first reading counts only if it is inrush,
        # otherwise the motor was simply already running when we started listening.
        if self._was_on is False or (self._was_on is None and inrush):
            self._on_since = reading.ts
        self._was_on = True
        recent = self._on_since is not None and reading.ts - self._on_since < th.start_window_s
        if inrush or recent:
            return MotorState.STARTING
        return MotorState.LOADED if current >= th.loaded_frac * th.rated_i else MotorState.LIGHT
