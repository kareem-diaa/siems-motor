"""Health score: Isolation Forest on window features, plain-English contributors and fault hints.

Training uses one healthy baseline session: calibrate (analytics/calibration.py), keep the steady
running windows, fit an Isolation Forest. The raw anomaly score is mapped linearly to 0-100 with
baseline median = 100 and floor = 0, where floor = baseline 0.5th percentile - 3 × IQR.
At run time the score is smoothed with an EMA. Hints are rules, never diagnoses.
"""

import json
import math
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from backend.app.analytics import features as ft
from backend.app.analytics.calibration import Calibration, from_baseline, retag
from backend.app.analytics.series import Frame
from backend.app.schema import Reading

N_ESTIMATORS = 200
SEED = 42
EMA_ALPHA = 0.3
BANDS = ((80.0, "Healthy"), (50.0, "Watch"), (-math.inf, "Alert"))
MIN_TRAIN_WINDOWS = 20  # 100 s of windows at one every 5 s, plus the first 30 s
MIN_FEATURE_COVERAGE = 0.8  # a feature present in fewer windows is dropped for this motor
TOP_N = 3
SIGNIFICANT_Z = 3.0
MIN_REL_SCALE = 0.01  # a feature must move by ≥ 1 % of its normal value to count as 1 scale
ABS_SCALE = {"imbalance_pct": 0.5, "i_std": 0.01, "pf_mean": 0.005}
IMBALANCE_HINT_PCT = 5.0  # same limit as the imbalance alert (rules.RuleThresholds)

# Plain-English meaning of a feature moving up or down. These are hints, not diagnoses.
MEANING = {
    ("vib_rms_mean", 1): "consistent with bearing friction",
    ("temp_rise", 1): "consistent with bearing friction or blocked ventilation",
    ("p_per_rpm", 1): "more power for the same speed, consistent with friction",
    ("imbalance_pct", 1): "consistent with a phase or supply imbalance",
    ("pf_mean", -1): "consistent with a lightly loaded motor",
    ("p_w_mean", -1): "consistent with reduced load or idle running",
    ("p_w_mean", 1): "consistent with extra load or friction",
    ("i_std", 1): "less steady current",
}
for _phase in ("i_rms_a", "i_rms_b", "i_rms_c"):
    MEANING[(_phase, 1)] = "more current than normal, consistent with friction or overload"
    MEANING[(_phase, -1)] = "less current than normal, consistent with reduced load"


def band_of(score: float) -> str:
    """Healthy (≥ 80), Watch (50-79) or Alert (< 50)."""
    return next(name for floor, name in BANDS if score >= floor)


@dataclass
class HealthModel:
    """A trained model and everything needed to score and explain a window."""

    forest: IsolationForest
    card: dict
    features: list[str] = field(init=False)
    calibration: Calibration = field(init=False)

    def __post_init__(self) -> None:
        self.features = list(self.card["features"])
        self.calibration = Calibration.from_dict(self.card["calibration"])

    @property
    def temp_ref_c(self) -> float | None:
        """Reference temperature for sensors without an ambient reading."""
        return self.card["temp_ref_c"]

    def vector(self, values: dict[str, float]) -> np.ndarray | None:
        """The model's features of a window as a row, or None if one of them is missing."""
        row = [values.get(name, math.nan) for name in self.features]
        return None if any(math.isnan(v) for v in row) else np.array([row])

    def raw_health(self, row: np.ndarray) -> np.ndarray:
        """0-100 health of feature rows, before smoothing."""
        score = self.forest.score_samples(row)
        mid, floor = self.card["score_median"], self.card["score_floor"]
        return np.clip((score - floor) / (mid - floor) * 100.0, 0.0, 100.0)

    def z_and_pct(self, name: str, x: float) -> tuple[float, float | None]:
        """Robust z-score of a value against the baseline, and its % change from normal."""
        stats = self.card["stats"][name]
        z = (x - stats["median"]) / stats["scale"]
        pct = (x - stats["median"]) / abs(stats["median"]) * 100 if abs(stats["median"]) > 1e-9 else None
        return z, pct

    def contributors(self, values: dict[str, float]) -> list[dict]:
        """The top features by robust z-score, with direction and plain-English text."""
        found = []
        for name in self.features:
            x = values.get(name, math.nan)
            if math.isnan(x):
                continue
            z, pct = self.z_and_pct(name, x)
            found.append(self._contributor(name, x, z, pct))
        found.sort(key=lambda c: -abs(c["z"]))
        return found[:TOP_N]

    def _contributor(self, name: str, x: float, z: float, pct: float | None) -> dict:
        label, unit = ft.LABELS[name]
        direction = 1 if z > 0 else -1
        significant = abs(z) >= SIGNIFICANT_Z
        normal = self.card["stats"][name]["median"]
        if name == "imbalance_pct" or pct is None:
            change = f"{x:.1f} {unit} (normal {normal:.1f})".replace("  ", " ")
        else:
            change = f"{pct:+.0f} % vs normal"
        meaning = MEANING.get((name, direction))
        text = f"{label} {change}" + (f" → {meaning}" if significant and meaning else "")
        return {
            "feature": name,
            "label": label,
            "value": x,
            "normal": normal,
            "unit": unit,
            "z": z,
            "pct": pct,
            "direction": "up" if direction > 0 else "down",
            "significant": significant,
            "text": text,
        }

    def hints(self, values: dict[str, float]) -> list[dict]:
        """Rule-based fault hints, worded "consistent with …"."""

        def up(name: str, min_pct: float = 0.0) -> bool:
            if name not in self.features or math.isnan(values.get(name, math.nan)):
                return False
            z, pct = self.z_and_pct(name, values[name])
            return z >= SIGNIFICANT_Z and (pct is None or pct >= min_pct)

        def near_normal(name: str, limit_pct: float = 10.0) -> bool:
            if name not in self.features or math.isnan(values.get(name, math.nan)):
                return True  # no load sensor: cannot say the load changed
            _, pct = self.z_and_pct(name, values[name])
            return pct is None or abs(pct) <= limit_pct

        out = []
        vib, temp, ppr = up("vib_rms_mean", 20.0), up("temp_rise"), up("p_per_rpm")
        if vib and (temp or ppr):
            parts = ["vibration up"] + (["temperature up"] if temp else []) + (["power per rpm up"] if ppr else [])
            strength = "strong" if temp and ppr else "partial"
            out.append(_hint("bearing_friction", f"Consistent with bearing friction: {', '.join(parts)}.", strength))
        elif vib:
            out.append(_hint("bearing_friction", "Vibration is well above normal. Consistent with early bearing friction.", "weak"))
        load_ok = near_normal("p_w_mean") and near_normal("i_rms_a")
        if temp and load_ok and not vib:
            out.append(_hint("blocked_ventilation", "Consistent with blocked ventilation: temperature rise is up at normal load.", "strong"))
        imbalance = values.get("imbalance_pct", math.nan)
        if not math.isnan(imbalance) and imbalance > IMBALANCE_HINT_PCT:
            out.append(_hint("phase_imbalance", f"Consistent with a phase imbalance: current imbalance {imbalance:.1f} %.", "strong"))
        limit, power = self.calibration.idle_limit_w, values.get("p_w_mean", math.nan)
        if limit is not None and not math.isnan(power) and power < limit:
            out.append(_hint("idle_running", f"Consistent with idle running: {power:.0f} W is under {limit:.0f} W.", "strong"))
        return out


def _hint(kind: str, text: str, strength: str) -> dict:
    return {"type": kind, "text": text, "strength": strength}


class TrainingError(ValueError):
    """The baseline cannot be used; the message says why in plain words."""


def train(
    frame: Frame,
    *,
    profile: str,
    session_id: str | None,
    claim: str | None,
    seed: int = SEED,
) -> HealthModel:
    """Fit a model on a healthy baseline frame. Raises TrainingError with a readable reason."""
    cal = from_baseline(frame, session_id)
    if cal is None:
        raise TrainingError(
            "The baseline has no steady running motor in it (no current, or too few readings)."
        )
    frame = retag(frame, cal)
    temp_ref = ft.reference_temp(frame)
    windows = ft.build_windows(frame, temp_ref)
    if len(windows) < MIN_TRAIN_WINDOWS:
        raise TrainingError(
            f"The baseline gives only {len(windows)} steady windows; at least "
            f"{MIN_TRAIN_WINDOWS} are needed (about 3 minutes of steady running)."
        )
    coverage = np.mean(~np.isnan(windows.matrix), axis=0)
    keep = [i for i, name in enumerate(ft.FEATURES) if coverage[i] >= MIN_FEATURE_COVERAGE]
    matrix = windows.matrix[:, keep]
    matrix = matrix[~np.isnan(matrix).any(axis=1)]
    if len(matrix) < MIN_TRAIN_WINDOWS or not keep:
        raise TrainingError("Too few complete windows: sensors dropped out during the baseline.")
    names = [ft.FEATURES[i] for i in keep]

    forest = IsolationForest(n_estimators=N_ESTIMATORS, random_state=seed).fit(matrix)
    scores = forest.score_samples(matrix)
    q25, q75 = np.percentile(scores, [25, 75])
    mid = float(np.median(scores))
    floor = float(np.percentile(scores, 0.5) - 3.0 * (q75 - q25))
    if mid - floor < 1e-6:
        floor = mid - 0.05  # a perfectly uniform baseline: keep the map defined

    stats = {}
    for column, name in enumerate(names):
        values = matrix[:, column]
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        scale = max(1.4826 * mad, MIN_REL_SCALE * abs(median), ABS_SCALE.get(name, 1e-9))
        stats[name] = {"median": median, "scale": scale}
    card = {
        "profile": profile,
        "features": names,
        "baseline_session_id": session_id,
        "baseline_claim": claim,
        "trained_at": time.time(),
        "n_windows": int(len(matrix)),
        "window_s": ft.WINDOW_S,
        "stride_s": ft.STRIDE_S,
        "n_estimators": N_ESTIMATORS,
        "random_state": seed,
        "score_median": mid,
        "score_floor": floor,
        "stats": stats,
        "temp_ref_c": temp_ref,
        "calibration": cal.to_dict(),
    }
    return HealthModel(forest, card)


def save(model: HealthModel, folder: Path) -> tuple[Path, Path]:
    """Write `<profile>.joblib` and its JSON card into `folder`. Returns both paths."""
    folder.mkdir(parents=True, exist_ok=True)
    slug = slugify(model.card["profile"])
    model_path, card_path = folder / f"{slug}.joblib", folder / f"{slug}.json"
    joblib.dump({"forest": model.forest, "card": model.card}, model_path)
    card_path.write_text(json.dumps(model.card, indent=2), encoding="utf-8")
    return model_path, card_path


def load(model_path: Path) -> HealthModel:
    """Read a model saved by `save`."""
    data = joblib.load(model_path)
    return HealthModel(data["forest"], data["card"])


def slugify(name: str) -> str:
    """File-name safe version of a profile name."""
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-") or "motor"


class HealthEngine:
    """Live scoring: keeps the last 30 s, emits one result every 5 s of data time.

    The result is a message for the browsers (type "health"). `score` is the smoothed value;
    it is None, with a `status` that says why, whenever there is nothing honest to show.
    """

    def __init__(self) -> None:
        self.model: HealthModel | None = None
        self._rows: deque[Reading] = deque()
        self._next_at: float | None = None
        self._ema: float | None = None

    def set_model(self, model: HealthModel | None) -> None:
        """Use a new model (or none). Starts the smoothing again."""
        self.model, self._ema, self._next_at = model, None, None

    def update(self, reading: Reading) -> dict | None:
        """Feed one reading in time order. Returns a result when a window is due."""
        self._rows.append(reading)
        while self._rows and reading.ts - self._rows[0].ts > ft.WINDOW_S + 1:
            self._rows.popleft()
        if self.model is None:
            return None
        if self._next_at is None:
            self._next_at = reading.ts + ft.WINDOW_S
        if reading.ts < self._next_at:
            return None
        self._next_at = reading.ts + ft.STRIDE_S
        return self._evaluate(reading.ts)

    def _evaluate(self, t_end: float) -> dict:
        model = self.model
        assert model is not None
        frame = Frame.from_readings(list(self._rows))
        base = {"type": "health", "ts": t_end, "score": None, "raw": None, "band": None,
                "contributors": [], "hints": [], "features": {}}
        values = ft.window_ending(frame, t_end, model.temp_ref_c)
        if values is None:
            return {**base, "status": "not_steady"}
        row = model.vector(values)
        if row is None:
            return {**base, "status": "incomplete", "features": _clean(values)}
        raw = float(model.raw_health(row)[0])
        self._ema = raw if self._ema is None else EMA_ALPHA * raw + (1 - EMA_ALPHA) * self._ema
        return {
            **base,
            "status": "ok",
            "score": self._ema,
            "raw": raw,
            "band": band_of(self._ema),
            "features": _clean(values),
            "contributors": model.contributors(values),
            "hints": model.hints(values),
        }


def _clean(values: dict[str, float]) -> dict[str, float | None]:
    return {k: None if math.isnan(v) else v for k, v in values.items()}
