"""Energy of a session from active power, with the device's own counter as a cross-check."""

import numpy as np

from backend.app import constants as c
from backend.app.analytics.series import Frame

MAX_GAP_S = 5.0  # a longer hole in the data is not counted as energy


def session_energy(frame: Frame) -> dict | None:
    """kWh by trapezoid integration of p_w, plus EGP, USD and kgCO₂ from the locked constants."""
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
    egp = c.kwh_to_egp(kwh)
    return {
        "kwh": kwh,
        "egp": egp,
        "usd": c.egp_to_usd(egp),
        "kgco2": c.kwh_to_kgco2(kwh),
        "duration_s": float(frame.ts[-1] - frame.ts[0]),
        "coverage": float(dt[both].sum() / total) if total > 0 else 0.0,
        "device_kwh": device,
        "mismatch_pct": (kwh - device) / device * 100 if device and device > 0 else None,
    }
