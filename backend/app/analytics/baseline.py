"""Baseline curve of a healthy session, the live curve on top of it, and where they differ.

Two kinds of baseline:
- cycle:  the motor starts and stops repeatedly. Values are pooled per 5 s bin of "seconds since
          the start" over all complete cycles (needs MIN_CYCLES). Band = p10-p90, line = median.
- steady: one long run without starts. Band and median come from the LOADED readings.
"""

import math
from dataclasses import dataclass

import numpy as np

from backend.app.analytics.series import Frame

BIN_S = 5.0
MIN_CYCLES = 3
MIN_STEADY_SAMPLES = 30
STEADY_WINDOW_S = 300.0  # how much of a live steady run is compared
MIN_DEVIATION_S = 6.0
# Outside the band by more than max(relative × median, floor) before it counts.
MARGINS = {
    "i_mean": (0.03, 0.05),
    "p_w": (0.03, 20.0),
    "pf": (0.03, 0.02),
    "rpm": (0.005, 5.0),
    "vib_rms": (0.03, 0.005),
    "temp_c": (0.02, 1.0),
}


@dataclass
class Baseline:
    """`median`, `lo`, `hi` are arrays (one per bin) for cycle kind, floats for steady kind."""

    kind: str
    cycles: int
    length_s: float | None
    median: np.ndarray | float
    lo: np.ndarray | float
    hi: np.ndarray | float


def cycle_starts(state: np.ndarray) -> list[int]:
    """Indices where the motor starts (first STARTING reading of each start)."""
    starting = state == "STARTING"
    previous = np.concatenate(([False], starting[:-1]))
    return [int(i) for i in np.flatnonzero(starting & ~previous)]


def build_baseline(frame: Frame, signal: str) -> Baseline | None:
    """Baseline of one signal, or None when the session is too short."""
    y, starts = frame.cols[signal], cycle_starts(frame.state)
    if len(starts) > MIN_CYCLES:  # the last start opens an unfinished cycle
        spans = list(zip(starts[:-1], starts[1:]))
        length = float(np.median([frame.ts[b] - frame.ts[a] for a, b in spans]))
        bins = int(length // BIN_S)
        if bins >= 1:
            pools: list[list[float]] = [[] for _ in range(bins)]
            for a, b in spans:
                index = ((frame.ts[a:b] - frame.ts[a]) // BIN_S).astype(int)
                for k, value in zip(index, y[a:b]):
                    if k < bins and not math.isnan(value):
                        pools[k].append(value)
            table = np.full((3, bins), np.nan)
            for k, pool in enumerate(pools):
                if len(pool) >= 3:
                    table[:, k] = np.percentile(pool, [50, 10, 90])
            return Baseline("cycle", len(spans), length, *table)
    loaded = y[(frame.state == "LOADED") & ~np.isnan(y)]
    if len(loaded) < MIN_STEADY_SAMPLES:
        return None
    p10, median, p90 = (float(v) for v in np.percentile(loaded, [10, 50, 90]))
    return Baseline("steady", len(starts), None, median, p10, p90)


def live_curve(
    frame: Frame, baseline: Baseline, signal: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """(x seconds, y, judged) of the live data. Only `judged` points can count as deviations.

    cycle:  the latest cycle, x = seconds since its start.
    steady: the last STEADY_WINDOW_S before the latest ts, only LOADED points judged.
    """
    y = frame.cols[signal]
    if baseline.kind == "cycle":
        starts = cycle_starts(frame.state)
        if not starts:
            return None
        a = starts[-1]
        return frame.ts[a:] - frame.ts[a], y[a:], np.ones(len(y) - a, dtype=bool)
    if not len(frame):
        return None
    keep = frame.ts >= frame.ts[-1] - STEADY_WINDOW_S
    ts = frame.ts[keep]
    return ts - ts[0], y[keep], frame.state[keep] == "LOADED"


def band_on(x: np.ndarray, baseline: Baseline) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(median, lo, hi) of the baseline at each x. NaN beyond the end of a cycle."""
    if baseline.kind == "steady":
        return tuple(np.full(len(x), v) for v in (baseline.median, baseline.lo, baseline.hi))
    index = (x // BIN_S).astype(int)
    size = len(baseline.median)
    inside, safe = (index >= 0) & (index < size), np.clip(index, 0, size - 1)
    arrays = (baseline.median, baseline.lo, baseline.hi)
    return tuple(np.where(inside, v[safe], np.nan) for v in arrays)


def _runs(flag: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flag.astype(int), [0]))))
    return list(zip(edges[::2], edges[1::2]))  # [start, end)


def find_deviations(x, y, median, lo, hi, judged, signal) -> list[dict]:
    """Stretches where the live curve stays outside the band for at least MIN_DEVIATION_S."""
    rel, floor = MARGINS.get(signal, (0.03, 0.0))
    with np.errstate(invalid="ignore"):
        margin = np.maximum(rel * np.abs(median), floor)
        flags = {"above": judged & (y > hi + margin), "below": judged & (y < lo - margin)}
    step = float(np.median(np.diff(x))) if len(x) > 1 else 1.0
    found = []
    for direction, flag in flags.items():
        for a, b in _runs(flag):
            duration = float(x[b - 1] - x[a] + step)
            if duration < MIN_DEVIATION_S:
                continue
            if direction == "above":
                i = a + int(np.argmax(y[a:b] - hi[a:b]))
                edge = float(hi[i])
            else:
                i = a + int(np.argmin(y[a:b] - lo[a:b]))
                edge = float(lo[i])
            pct = (float(y[i]) - edge) / abs(edge) * 100 if abs(edge) > 1e-9 else None
            found.append(
                {
                    "t_start": float(x[a]),
                    "t_end": float(x[b - 1]),
                    "duration_s": duration,
                    "direction": direction,
                    "peak": float(y[i]),
                    "edge": edge,
                    "pct": pct,
                }
            )
    return sorted(found, key=lambda d: d["t_start"])
