"""Stored readings as aligned arrays: derived signals, downsampling, JSON conversion."""

import math
import warnings
from dataclasses import dataclass

import numpy as np

from backend.app.schema import MEASUREMENT_FIELDS, Reading

DERIVED = ("i_mean", "imbalance_pct", "temp_rise")
COLUMNS = (*MEASUREMENT_FIELDS, *DERIVED)
MAX_POINTS = 1200
MIN_IMBALANCE_A = 0.1  # below this mean current the imbalance % is meaningless


def _nan(value: float | None) -> float:
    return math.nan if value is None else float(value)


def _derive(cols: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """i_mean, NEMA current imbalance (max deviation from the mean ÷ mean × 100), temp rise."""
    phases = np.vstack([cols["ia"], cols["ib"], cols["ic"]])
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns are expected
        mean = np.nanmean(phases, axis=0)
        deviation = np.nanmax(np.abs(phases - mean), axis=0)
        count = np.sum(~np.isnan(phases), axis=0)
        imbalance = np.where(
            (count >= 2) & (mean >= MIN_IMBALANCE_A), deviation / mean * 100, np.nan
        )
    rise = cols["temp_c"] - cols["temp_amb_c"]
    return {"i_mean": mean, "imbalance_pct": imbalance, "temp_rise": rise}


def derive_one(reading: Reading) -> dict[str, float | None]:
    """Derived values of a single reading; None where they cannot be computed."""
    names = ("ia", "ib", "ic", "temp_c", "temp_amb_c")
    cols = {name: np.array([_nan(getattr(reading, name))]) for name in names}
    return {k: None if np.isnan(v[0]) else float(v[0]) for k, v in _derive(cols).items()}


@dataclass
class Frame:
    """Readings as arrays, oldest first. Missing values are NaN."""

    ts: np.ndarray
    state: np.ndarray  # dtype=object: a state string or None
    cols: dict[str, np.ndarray]  # every name in COLUMNS

    def __len__(self) -> int:
        return len(self.ts)

    @classmethod
    def from_rows(cls, rows: list[tuple]) -> "Frame":
        """Rows in Database.readings() order: ts, state, then MEASUREMENT_FIELDS."""
        ts = np.array([r[0] for r in rows], dtype=float)
        state = np.array([r[1] for r in rows], dtype=object)
        cols = {
            name: np.array([_nan(r[2 + i]) for r in rows], dtype=float)
            for i, name in enumerate(MEASUREMENT_FIELDS)
        }
        cols.update(_derive(cols))
        return cls(ts, state, cols)

    @classmethod
    def from_readings(cls, readings: list[Reading]) -> "Frame":
        """Same, from Reading objects (used by tests and replay)."""
        fields = MEASUREMENT_FIELDS
        return cls.from_rows([(r.ts, r.state, *(getattr(r, f) for f in fields)) for r in readings])

    def mask(self, keep: np.ndarray) -> "Frame":
        """The rows where `keep` is True."""
        return Frame(self.ts[keep], self.state[keep], {k: v[keep] for k, v in self.cols.items()})


def downsample(frame: Frame, max_points: int = MAX_POINTS) -> tuple[Frame, int]:
    """Average neighbouring rows so a long session still draws fast. Returns (frame, step)."""
    n = len(frame)
    if n <= max_points:
        return frame, 1
    step = math.ceil(n / max_points)
    starts = np.arange(0, n, step)

    def bucket_mean(values: np.ndarray) -> np.ndarray:
        valid = ~np.isnan(values)
        total = np.add.reduceat(np.where(valid, values, 0.0), starts)
        count = np.add.reduceat(valid.astype(float), starts)
        return np.where(count > 0, total / np.maximum(count, 1), np.nan)

    cols = {name: bucket_mean(values) for name, values in frame.cols.items()}
    return Frame(bucket_mean(frame.ts), frame.state[starts], cols), step


def jsonable(values: np.ndarray, digits: int = 4) -> list[float | None]:
    """NaN becomes null, so the browser shows "—" instead of 0."""
    return [None if math.isnan(v) else round(float(v), digits) for v in values]
