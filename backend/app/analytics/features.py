"""Window features for the health model (CLAUDE.md §4).

A window is the last WINDOW_S seconds, recomputed every STRIDE_S. Only steady running rows
(LOADED or LIGHT) are used, and a window must be at least 90 % one of them: LOADED and LIGHT
are different operating points, so a window that straddles both (or a stop, or a start) gives
no features. STOPPED and STARTING rows never count.
A feature that cannot be computed is NaN (never 0).
"""

import math
import warnings
from dataclasses import dataclass

import numpy as np

from backend.app.analytics.series import Frame

WINDOW_S = 30.0
STRIDE_S = 5.0
MIN_ROW_FRACTION = 0.8  # rows present in the window, of one per second
MIN_STEADY_FRACTION = 0.9  # of the rows present, share that must be in one steady state
REFERENCE_TEMP_S = 60.0  # no ambient sensor: the first minute of a session is the reference
STEADY_STATES = ("LOADED", "LIGHT")

FEATURES = (
    "i_rms_a",
    "i_rms_b",
    "i_rms_c",
    "imbalance_pct",
    "pf_mean",
    "p_w_mean",
    "p_per_rpm",
    "vib_rms_mean",
    "temp_rise",
    "i_std",
)
LABELS = {
    "i_rms_a": ("Current A", "A"),
    "i_rms_b": ("Current B", "A"),
    "i_rms_c": ("Current C", "A"),
    "imbalance_pct": ("Current imbalance", "%"),
    "pf_mean": ("Power factor", ""),
    "p_w_mean": ("Active power", "W"),
    "p_per_rpm": ("Power per rpm", "W/rpm"),
    "vib_rms_mean": ("Vibration RMS", "g"),
    "temp_rise": ("Temperature rise", "°C"),
    "i_std": ("Current stability (std)", "A"),
}


@dataclass
class Windows:
    """Feature windows of a frame: `t_end` (ts of each window end) and a matrix (n × FEATURES)."""

    t_end: np.ndarray
    matrix: np.ndarray

    def __len__(self) -> int:
        return len(self.t_end)


def steady_mask(frame: Frame) -> np.ndarray:
    """True for rows where the motor is running steadily (LOADED or LIGHT)."""
    return np.isin(frame.state, STEADY_STATES)


def reference_temp(frame: Frame) -> float | None:
    """Mean motor temperature of the first minute: the reference when there is no ambient."""
    if not len(frame):
        return None
    first = frame.cols["temp_c"][frame.ts <= frame.ts[0] + REFERENCE_TEMP_S]
    first = first[~np.isnan(first)]
    return float(first.mean()) if len(first) else None


def _mean(values: np.ndarray) -> float:
    values = values[~np.isnan(values)]
    return float(values.mean()) if len(values) else math.nan


def imbalance_nema(currents: list[float]) -> float:
    """NEMA imbalance: largest deviation from the mean, as % of the mean. NaN below 2 phases."""
    present = [c for c in currents if not math.isnan(c)]
    if len(present) < 2:
        return math.nan
    mean = sum(present) / len(present)
    if mean <= 0:
        return math.nan
    return max(abs(c - mean) for c in present) / mean * 100


def features_of(rows: Frame, temp_ref: float | None = None) -> dict[str, float]:
    """The feature dict of the rows of one window (already restricted to steady rows)."""
    cols = rows.cols
    phases = [_mean(cols[name]) for name in ("ia", "ib", "ic")]
    rpm, power = _mean(cols["rpm"]), _mean(cols["p_w"])
    rise = cols["temp_c"] - cols["temp_amb_c"]
    if np.all(np.isnan(rise)) and temp_ref is not None:  # no ambient sensor
        rise = cols["temp_c"] - temp_ref
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns are expected
        spread = np.nanstd(cols["i_mean"]) if np.any(~np.isnan(cols["i_mean"])) else math.nan
    return {
        "i_rms_a": phases[0],
        "i_rms_b": phases[1],
        "i_rms_c": phases[2],
        "imbalance_pct": imbalance_nema(phases),
        "pf_mean": _mean(cols["pf"]),
        "p_w_mean": power,
        "p_per_rpm": power / rpm if rpm and not math.isnan(rpm * power) else math.nan,
        "vib_rms_mean": _mean(cols["vib_rms"]),
        "temp_rise": _mean(rise),
        "i_std": float(spread),
    }


def window_ending(
    frame: Frame, t_end: float, temp_ref: float | None = None, window_s: float = WINDOW_S
) -> dict[str, float] | None:
    """Features of the window (t_end - window_s, t_end], or None if it is not steady running."""
    lo = int(np.searchsorted(frame.ts, t_end - window_s, side="right"))
    hi = int(np.searchsorted(frame.ts, t_end, side="right"))
    rows = hi - lo
    if rows < MIN_ROW_FRACTION * window_s:
        return None
    states = frame.state[lo:hi]
    for state in STEADY_STATES:
        same = states == state
        if same.mean() >= MIN_STEADY_FRACTION:
            keep = np.zeros(len(frame), dtype=bool)
            keep[lo:hi] = same
            return features_of(frame.mask(keep), temp_ref)
    return None


def build_windows(
    frame: Frame,
    temp_ref: float | None = None,
    window_s: float = WINDOW_S,
    stride_s: float = STRIDE_S,
) -> Windows:
    """All steady windows of a frame, one every `stride_s`, oldest first."""
    if len(frame) < 2:
        return Windows(np.empty(0), np.empty((0, len(FEATURES))))
    ends, rows = [], []
    t_end = frame.ts[0] + window_s
    while t_end <= frame.ts[-1] + 1e-9:
        found = window_ending(frame, t_end, temp_ref, window_s)
        if found is not None:
            ends.append(t_end)
            rows.append([found[name] for name in FEATURES])
        t_end += stride_s
    return Windows(np.array(ends), np.array(rows).reshape(len(rows), len(FEATURES)))
