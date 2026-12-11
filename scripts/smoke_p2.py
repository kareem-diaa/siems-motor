"""P2 acceptance test: health score, contributors, idle waste and the locked-constant money.

Runs the real app in memory (simulator at ×60, temporary database), so no server is needed.

Usage: python -m scripts.smoke_p2
"""

import math
import os
import sys
import tempfile
import threading
from pathlib import Path
from statistics import median

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from scripts.train_baseline import record

TIME_LIMIT_S = 120
HEALTHY_SIM_S = 300
BEARING_SIM_S = 120
failures = 0


def check(name: str, ok: bool, detail: str) -> None:
    """Print one PASS/FAIL line."""
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name} [{detail}]", flush=True)


def watch(ws, sim_seconds: int, until_ts: float | None = None) -> tuple[list[dict], float]:
    """Health messages of the next `sim_seconds` simulated seconds, and the last ts seen."""
    health, start, ts = [], None, 0.0
    while True:
        message = ws.receive_json()
        if message["type"] == "reading":
            ts = message["reading"]["ts"]
            start = ts if start is None else start
            if ts - start >= sim_seconds:
                return health, ts
        elif message["type"] == "health":
            health.append(message)


def scored(messages: list[dict]) -> list[dict]:
    return [m for m in messages if m["score"] is not None]


def run(client: TestClient) -> None:
    """All checks, in the order of BUILD_PLAN P2."""
    runtime = client.app.state.runtime
    baseline_id = record(runtime.db, minutes=15, mode="continuous", seed=1)
    trained = client.post("/api/model/train", json={"session_id": baseline_id})
    card = trained.json()["card"]
    check("train: baseline session → model", trained.status_code == 201,
          f"{card['n_windows']} windows, features {len(card['features'])}, baseline {card['baseline_claim']}")
    cal = trained.json()["calibration"]
    check("calibration: from the baseline, not the nameplate",
          cal["source"] == "baseline" and not cal["unverified"],
          f"running {cal['i_run_a']:.2f} A, {cal['p_run_w']:.0f} W, idle < {cal['idle_limit_w']:.0f} W")

    with client.websocket_connect("/ws/live") as ws:
        client.post("/api/sim/speed", json={"speed": 60})
        health, _ = watch(ws, HEALTHY_SIM_S)
        values = [m["score"] for m in scored(health)]
        check("healthy: health median ≥ 85", len(values) >= 40 and median(values) >= 85,
              f"median {median(values):.0f}, min {min(values):.0f}, {len(values)} windows")

        session = client.post("/api/sessions/start", json={"name": "smoke idle", "condition": "faulty"}).json()
        client.post("/api/sim/fault", json={"type": "idle_running", "severity": 1, "ramp_s": 0})
        watch(ws, 90)
        client.post("/api/sessions/stop")
        client.delete("/api/sim/fault")
        energy = client.get(f"/api/energy/session/{session['id']}").json()["energy"]
        idle = energy["idle"]
        check("idle: idle_kwh > 0", idle["kwh"] > 0, f"{idle['kwh'] * 1000:.1f} Wh over {idle['seconds']:.0f} s")
        money_ok = all(
            math.isclose(idle[key], idle["kwh"] * factor, rel_tol=1e-9)
            for key, factor in (("egp", 2.55), ("kgco2", 0.411))
        ) and math.isclose(idle["usd"], idle["kwh"] * 2.55 / 53.0, rel_tol=1e-9)
        check("idle: EGP == kWh × 2.55, kgCO2 == kWh × 0.411 (rel 1e-9)", money_ok,
              f"EGP {idle['egp']:.4f}, kgCO2 {idle['kgco2']:.5f}")
        check("energy: projection is labelled and uses 6,000 h/yr",
              energy["projection"]["hours_per_year"] == 6000, energy["projection"]["formula"])
        watch(ws, 90)  # let the health window recover before the next fault

        _, injected_at = watch(ws, 1)
        client.post("/api/sim/fault", json={"type": "bearing_friction", "severity": 0.7, "ramp_s": 20})
        health, _ = watch(ws, BEARING_SIM_S)
        late = scored([m for m in health if m["ts"] > injected_at + BEARING_SIM_S / 2])
        below = [m["ts"] - injected_at for m in scored(health) if m["score"] < 50]
        top = [c["feature"] for c in late[-1]["contributors"]]
        check("bearing 0.7: health median ≤ 50 within 120 simulated s",
              median(m["score"] for m in late) <= 50,
              f"median of windows 60-120 s after injection {median(m['score'] for m in late):.0f}; "
              f"first below 50 at +{min(below, default=float('nan')):.0f} s")
        check("bearing 0.7: top-3 contributors contain vib_rms_mean", "vib_rms_mean" in top,
              f"{top}; \"{late[-1]['contributors'][0]['text']}\"")
        hints = [h["type"] for h in late[-1]["hints"]]
        check("bearing 0.7: hint says 'consistent with bearing friction'",
              "bearing_friction" in hints and "Consistent with" in late[-1]["hints"][0]["text"], str(hints))

    types = {a["type"] for a in client.get("/api/alerts").json()["alerts"]}
    check("alerts: idle_running and health_drop were raised", {"idle_running", "health_drop"} <= types,
          str(sorted(types)))

    # A single-phase demo: the model trains on the features the profile has, and says so.
    single = record(runtime.db, minutes=10, mode="continuous", seed=3)
    runtime.db._conn.execute("UPDATE readings SET ib = NULL, ic = NULL, vb = NULL, vc = NULL WHERE session_id = ?", (single,))
    runtime.db._conn.commit()
    reply = client.post("/api/model/train", json={"session_id": single})
    features = reply.json()["card"]["features"] if reply.status_code == 201 else []
    check("single-phase profile trains on available features only",
          reply.status_code == 201 and "i_rms_b" not in features and "imbalance_pct" not in features
          and "i_rms_a" in features, f"{features}")


def give_up() -> None:
    """The stream went silent: fail instead of waiting for ever."""
    print(f"FAIL timeout: not finished after {TIME_LIMIT_S} s", flush=True)
    os._exit(1)


def main() -> int:
    """Run with a temporary database. Returns the exit code."""
    sys.stdout.reconfigure(encoding="utf-8")
    watchdog = threading.Timer(TIME_LIMIT_S, give_up)
    watchdog.daemon = True
    watchdog.start()
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(_env_file=None, source="simulator", db_path=Path(folder) / "smoke.db",
                            sim_mode="continuous", sim_seed=42)
        with TestClient(create_app(settings)) as client:
            run(client)
    watchdog.cancel()
    print("P2 smoke test:", "FAILED" if failures else "all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
