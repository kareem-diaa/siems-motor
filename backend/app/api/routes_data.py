"""Read-only analysis endpoints for the pages: series, overlay, energy, compare, factory case.

`scope` is `live` (everything received since the app started) or a session id.
"""

import asyncio
from dataclasses import dataclass
from typing import Annotated

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from backend.app import constants as c
from backend.app.analytics import baseline as bl
from backend.app.analytics.energy import session_energy
from backend.app.analytics.series import COLUMNS, Frame, downsample, jsonable
from backend.app.api.deps import RuntimeDep
from backend.app.claims import Claim
from backend.app.runtime import Runtime
from backend.app.schema import Session

router = APIRouter(prefix="/api")
LIVE = "live"
OVERLAY_SIGNALS = {"i_mean": "A", "p_w": "W", "pf": "", "rpm": "rpm", "vib_rms": "g", "temp_c": "°C"}
FEATURES = (
    ("i_mean", "Mean current", "A"),
    ("imbalance_pct", "Current imbalance", "%"),
    ("p_w", "Active power", "W"),
    ("pf", "Power factor", ""),
    ("rpm", "Speed", "rpm"),
    ("p_per_rpm", "Power per rpm", "W/rpm"),
    ("vib_rms", "Vibration (RMS)", "g"),
    ("temp_c", "Motor temperature", "°C"),
)


@dataclass
class Scope:
    """Data of one scope with its label. `claim` is None when there is no data (shown as —)."""

    frame: Frame
    claim: Claim | None
    name: str
    session: Session | None


async def load_scope(runtime: Runtime, scope: str, range_s: float | None = None) -> Scope:
    """Read a scope from the database. Ranges count back from the scope's latest ts."""
    await runtime.flush()
    if scope == LIVE:
        rows = await asyncio.to_thread(
            runtime.db.readings, since_rx=runtime.run_started_rx, range_s=range_s
        )
        claim, name, session = runtime.source.claim, "Live run", None
    else:
        session = await asyncio.to_thread(runtime.db.get_session, scope)
        if session is None:
            raise HTTPException(404, f"no such session: {scope}")
        rows = await asyncio.to_thread(runtime.db.readings, session_id=scope, range_s=range_s)
        claim, name = session.claim, session.name
    frame = Frame.from_rows(rows)
    return Scope(frame, claim if len(frame) else None, name, session)


def weakest(*claims: Claim | None) -> Claim | None:
    """Simulated wins over Measured: a chart that mixes them is not Measured."""
    present = [x for x in claims if x]
    if not present:
        return None
    return Claim.SIMULATED if Claim.SIMULATED in present else present[0]


@router.get("/series")
async def series(
    runtime: RuntimeDep,
    scope: str = LIVE,
    range_s: Annotated[float | None, Query(gt=0, le=86400)] = None,
    signals: str = "i_mean,p_w,pf,vib_rms,temp_c",
) -> dict:
    """Signals over time. `x` is seconds relative to the latest ts of the scope (0 = latest)."""
    names = [name for name in signals.split(",") if name]
    unknown = [name for name in names if name not in COLUMNS]
    if unknown or not names:
        raise HTTPException(422, f"signals must be from {list(COLUMNS)}, got {unknown or 'none'}")
    loaded = await load_scope(runtime, scope, range_s)
    frame = loaded.frame
    t_end = float(frame.ts.max()) if len(frame) else None
    small, step = downsample(frame)
    return {
        "scope": scope,
        "name": loaded.name,
        "claim": loaded.claim,
        "n_raw": len(frame),
        "step": step,
        "t_end": t_end,
        "x": jsonable(small.ts - (t_end or 0.0), 3),
        "state": small.state.tolist(),
        "series": {name: jsonable(small.cols[name]) for name in names},
    }


@router.get("/overlay")
async def overlay(
    runtime: RuntimeDep, signal: str = "i_mean", baseline: str | None = None, scope: str = LIVE
) -> dict:
    """Baseline band of a healthy session, the live curve on top, and the deviations."""
    if signal not in OVERLAY_SIGNALS:
        raise HTTPException(422, f"signal must be one of {list(OVERLAY_SIGNALS)}")
    if not baseline:
        return {"baseline": None, "message": "Choose or record a healthy baseline session."}
    base = await load_scope(runtime, baseline)
    if base.session is None:
        raise HTTPException(422, "the baseline must be a recorded session")
    model = bl.build_baseline(base.frame, signal)
    if model is None:
        raise HTTPException(
            422,
            "The baseline session is too short: it needs 3 complete start-to-start cycles "
            "or 30 s of LOADED data.",
        )
    live = await load_scope(runtime, scope)
    info = {
        "session_id": base.session.id,
        "name": base.name,
        "claim": base.claim,
        "kind": model.kind,
        "cycles": model.cycles,
        "length_s": model.length_s,
    }
    result = {
        "signal": signal,
        "unit": OVERLAY_SIGNALS[signal],
        "baseline": info,
        "live": {"scope": scope, "name": live.name, "claim": live.claim, "x": [], "y": []},
        "band": {"median": [], "lo": [], "hi": []},
        "deviations": [],
        "claim": weakest(base.claim, live.claim),
        "message": None,
    }
    curve = bl.live_curve(live.frame, model, signal)
    if curve is None:
        result["message"] = (
            "No complete motor start in the live data yet. Wait for the next start, or "
            "record a baseline in continuous mode."
        )
        return result
    x, y, judged = curve
    median, lo, hi = bl.band_on(x, model)
    result["live"]["x"], result["live"]["y"] = jsonable(x, 2), jsonable(y)
    result["band"] = {"median": jsonable(median), "lo": jsonable(lo), "hi": jsonable(hi)}
    result["deviations"] = bl.find_deviations(x, y, median, lo, hi, judged, signal)
    return result


@router.get("/energy")
async def energy(runtime: RuntimeDep, scope: str = LIVE) -> dict:
    """Energy, cost and CO₂ of a scope, from the locked constants.

    Idle energy uses the calibration in use (baseline, or the unverified nameplate before one
    exists). `claim` covers the measured numbers; `energy.projection` is always Projected.
    """
    loaded = await load_scope(runtime, scope)
    cal = runtime.calibration
    return {
        "scope": scope,
        "name": loaded.name,
        "claim": loaded.claim,
        "energy": session_energy(loaded.frame, cal),
        "calibration": {"source": cal.source, "unverified": cal.source == "nameplate"},
    }


@router.get("/energy/session/{session_id}")
async def session_energy_route(session_id: str, runtime: RuntimeDep) -> dict:
    """Energy, cost, CO₂, idle waste and the annual projection of one recorded session."""
    return await energy(runtime, session_id)


def _feature_stats(frame: Frame) -> tuple[dict, int]:
    loaded = frame.mask(frame.state == "LOADED")
    cols = dict(loaded.cols)
    with np.errstate(all="ignore"):
        cols["p_per_rpm"] = loaded.cols["p_w"] / loaded.cols["rpm"]
    stats = {}
    for key, _, _ in FEATURES:
        values = cols[key][~np.isnan(cols[key])]
        stats[key] = (float(values.mean()), float(values.std())) if len(values) else None
    return stats, len(loaded)


@router.get("/compare")
async def compare(runtime: RuntimeDep, a: str, b: str) -> dict:
    """Mean ± std of the main features of two scopes, on LOADED readings only."""
    first, second = await load_scope(runtime, a), await load_scope(runtime, b)
    stats_a, loaded_a = _feature_stats(first.frame)
    stats_b, loaded_b = _feature_stats(second.frame)
    rows = []
    for key, label, unit in FEATURES:
        x, y = stats_a[key], stats_b[key]
        pct = (y[0] - x[0]) / abs(x[0]) * 100 if x and y and x[0] else None
        rows.append(
            {
                "feature": key,
                "label": label,
                "unit": unit,
                "a_mean": x[0] if x else None,
                "a_std": x[1] if x else None,
                "b_mean": y[0] if y else None,
                "b_std": y[1] if y else None,
                "pct": pct,
            }
        )

    def meta(scope: Scope, n_loaded: int) -> dict:
        return {"name": scope.name, "claim": scope.claim, "session": scope.session,
                "n_loaded": n_loaded}

    return {
        "a": meta(first, loaded_a),
        "b": meta(second, loaded_b),
        "rows": rows,
        "claim": weakest(first.claim, second.claim),
    }


@router.get("/factory-case")
async def factory_case() -> dict:
    """The Week 3 factory model, computed from the locked constants. All Projected."""
    kwh = c.BASELINE_KWH_YR
    scenarios = []
    for name, scenario in c.SAVINGS_SCENARIOS.items():
        saved = kwh * scenario["pct"]
        egp = c.kwh_to_egp(saved)
        scenarios.append(
            {
                "name": name,
                "pct": scenario["pct"] * 100,
                "kwh_yr": saved,
                "egp_yr": egp,
                "usd_yr": c.egp_to_usd(egp),
                "tco2_yr": c.kwh_to_kgco2(saved) / 1000,
            }
        )
    finance = [
        {
            "case": case,
            "payback_yr": payback,
            "npv_usd": c.NPV_USD.get(case),
            "roi_pct": c.ROI_PCT.get(case),
        }
        for case, payback in c.PAYBACK_YR.items()
    ]
    egp_baseline = c.kwh_to_egp(kwh)
    return {
        "baseline": {
            "kwh_yr": kwh,
            "egp_yr": egp_baseline,
            "usd_yr": c.egp_to_usd(egp_baseline),
            "tco2_yr": c.kwh_to_kgco2(kwh) / 1000,
        },
        "scenarios": scenarios,
        "finance": finance,
        "capex_usd": c.CAPEX_USD,
        "opex_usd_yr": c.OPEX_USD_YR,
        "source": (
            "Week 3 financial model (6 Dec 2026): one pilot = 3 motors, 5 years, excl. VAT. "
            "Baseline: 55 kW compressor, 70 % load factor, 6,000 h/yr. Tariff EGP "
            f"{c.TARIFF_EGP_PER_KWH}/kWh (EgyptERA / Arab Finance, 14 May 2026), EGP "
            f"{c.EGP_PER_USD:.0f}/USD (CBE, 27 Nov 2026), {c.EF_KGCO2_PER_KWH} kgCO₂/kWh (IFI)."
        ),
    }
