"""Energy of a session from active power, with the device's own counter as a cross-check.

Money and CO₂ always come from the locked constants (kWh × 2.55 EGP, ÷ 53 USD, × 0.411 kgCO₂).
Idle energy is the energy used while the motor ran below the calibrated idle power limit for at
least `idle_min_s`; it is wasted energy, not an estimate of savings.
"""

import numpy as np

from backend.app import constants as c
from backend.app.analytics.calibration import Calibration
from backend.app.analytics.series import Frame

MAX_GAP_S = 5.0  # a longer hole in the data is not counted as energy
# The 6,000 h/yr of the locked Week 1 baseline (55 kW compressor), used for the projection only.
ANNUAL_HOURS = 6000


def money(kwh: float) -> dict:
    """EGP, USD and kgCO₂ of an amount of energy, from the locked constants."""
    egp = c.kwh_to_egp(kwh)
    return {"kwh": kwh, "egp": egp, "usd": c.egp_to_usd(egp), "kgco2": c.kwh_to_kgco2(kwh)}


def _kwh(frame_ts: np.ndarray, p: np.ndarray, rows: np.ndarray) -> float:
    """Trapezoid kWh over the intervals whose both ends are in `rows`."""
    dt = np.clip(np.diff(frame_ts), 0.0, MAX_GAP_S)
    use = rows[:-1] & rows[1:] & ~np.isnan(p[:-1]) & ~np.isnan(p[1:])
    return float(np.sum(((p[:-1] + p[1:]) / 2)[use] * dt[use]) / 3.6e6)


def idle_energy(frame: Frame, cal: Calibration) -> dict | None:
    """Idle running in a frame: seconds, episodes and the energy used while idle.

    Idle = running (mean current above the calibrated "on" level) with p_w below the calibrated
    idle limit, for at least `idle_min_s` in a row. None when there is no power reference.
    """
    limit = cal.idle_limit_w
    if limit is None or len(frame) < 2:
        return None
    current, p = frame.cols["i_mean"], frame.cols["p_w"]
    with np.errstate(invalid="ignore"):
        low = (current >= cal.on_a) & (p < limit)
    idle = np.zeros(len(frame), dtype=bool)
    start = None
    for i in range(len(frame) + 1):
        if i < len(frame) and low[i]:
            start = i if start is None else start
        elif start is not None:
            if frame.ts[i - 1] - frame.ts[start] >= cal.idle_min_s:
                idle[start:i] = True
            start = None
    episodes = int(np.sum(np.diff(np.concatenate(([0], idle.astype(int)))) == 1))
    seconds = float(np.sum(np.clip(np.diff(frame.ts), 0.0, MAX_GAP_S)[idle[:-1] & idle[1:]]))
    return {
        **money(_kwh(frame.ts, p, idle)),
        "seconds": seconds,
        "episodes": episodes,
        "limit_w": limit,
        "normal_w": cal.p_run_w,
        "calibration": cal.source,
    }


def projection(kwh: float, duration_s: float, idle_kwh: float | None = None) -> dict | None:
    """What the same use would be over ANNUAL_HOURS hours a year. Always Projected.

    kWh/yr = kWh ÷ hours covered × 6,000 h. It assumes the whole year looks like this
    session, and it is for the motor that was measured, not for the 55 kW compressor.
    """
    hours = duration_s / 3600.0
    if hours <= 0:
        return None
    scale = ANNUAL_HOURS / hours
    return {
        "hours_per_year": ANNUAL_HOURS,
        "formula": f"kWh ÷ {hours:.3f} h × {ANNUAL_HOURS:,} h/yr",
        **money(kwh * scale),
        "idle": money(idle_kwh * scale) if idle_kwh is not None else None,
    }


def session_energy(frame: Frame, cal: Calibration | None = None) -> dict | None:
    """kWh by trapezoid integration of p_w, plus EGP, USD and kgCO₂ from the locked constants.

    With a calibration the result also holds `idle` (see idle_energy) and the annual projection.
    """
    if len(frame) < 2:
        return None
    dt = np.clip(np.diff(frame.ts), 0.0, MAX_GAP_S)
    p = frame.cols["p_w"]
    both = ~np.isnan(p[:-1]) & ~np.isnan(p[1:])
    kwh = float(np.sum(((p[:-1] + p[1:]) / 2)[both] * dt[both]) / 3.6e6)
    total = float(dt.sum())
    counter = frame.cols["energy_kwh"]
    counter = counter[~np.isnan(counter)]
    device = float(counter[-1] - counter[0]) if len(counter) >= 2 else None
    idle = idle_energy(frame, cal) if cal is not None else None
    duration = float(frame.ts[-1] - frame.ts[0])
    return {
        **money(kwh),
        "duration_s": duration,
        "coverage": float(dt[both].sum() / total) if total > 0 else 0.0,
        "device_kwh": device,
        "mismatch_pct": (kwh - device) / device * 100 if device and device > 0 else None,
        "idle": idle,
        "projection": projection(kwh, duration, idle["kwh"] if idle else None),
    }
