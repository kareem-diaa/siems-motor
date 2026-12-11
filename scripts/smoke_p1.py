"""P1 acceptance test (API and static checks). Runs the real app in memory, so no server is needed.

The page itself (7 routes, console errors, data-claim badges, 1920x1080) is checked in a browser:
see the manual checklist in the P1 report.

Usage: python -m scripts.smoke_p1
"""

import math
import re
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import constants as c
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.sources.simulator import CYCLE_S

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
PAGES = ["overview", "trends", "overlay", "alerts", "energy", "report", "settings"]
failures = 0


def check(name: str, ok: bool, detail: str) -> None:
    """Print one PASS/FAIL line."""
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name} [{detail}]", flush=True)


def collect(ws, seconds: int) -> list[dict]:
    """The next `seconds` readings (alert messages are skipped)."""
    out: list[dict] = []
    while len(out) < seconds:
        message = ws.receive_json()
        if message["type"] == "reading":
            out.append(message)
    return out


def static_checks(client: TestClient) -> None:
    """Page modules exist, no external URLs, no hand-formatted numbers in pages."""
    missing = [p for p in PAGES if not (FRONTEND / "js" / "pages" / f"{p}.js").exists()]
    check("pages: all 7 modules exist", not missing, f"missing {missing}" if missing else "7/7")
    sources = [*FRONTEND.glob("js/**/*.js"), FRONTEND / "index.html", FRONTEND / "src.css"]
    external = [str(f.name) for f in sources if re.search(r"https?://(?!localhost|www\.w3\.org/)", f.read_text("utf8"))]
    check("no CDN or external URLs in frontend code", not external, f"found in {external}" if external else "none")
    manual = [p for p in PAGES if "toFixed" in (FRONTEND / "js" / "pages" / f"{p}.js").read_text("utf8")]
    check("numbers only through ui.js helpers (no toFixed in pages)", not manual, str(manual) if manual else "ok")
    page = client.get("/")
    check("GET / serves the page", page.status_code == 200 and "js/app.js" in page.text, f"HTTP {page.status_code}")


def run(client: TestClient) -> None:
    """All API checks."""
    static_checks(client)
    with client.websocket_connect("/ws/live") as ws:
        client.post("/api/sim/speed", json={"speed": 60})

        # --- state tags in duty-cycle mode, and a healthy baseline of 5 cycles
        base = client.post("/api/sessions/start", json={"name": "base", "condition": "healthy"}).json()
        messages = collect(ws, 5 * CYCLE_S)
        client.post("/api/sessions/stop")
        states = {m["state"] for m in messages}
        check("state tags: duty cycle shows STOPPED, STARTING, LOADED and LIGHT",
              states == {"STOPPED", "STARTING", "LOADED", "LIGHT"}, str(sorted(states)))

        # --- bearing fault leaves the normal band
        client.post("/api/sim/fault", json={"type": "bearing_friction", "severity": 0.8, "ramp_s": 20})
        collect(ws, 2 * CYCLE_S + 60)  # end mid-cycle: the live curve is the latest cycle
        over = client.get("/api/overlay", params={"signal": "vib_rms", "baseline": base["id"]}).json()
        found = [d for d in over["deviations"] if d["direction"] == "above"]
        check("overlay: bearing fault leaves the vibration band (above)",
              bool(found) and over["claim"] == "Simulated",
              f"{len(found)} deviation(s), peak +{found[0]['pct']:.0f} %" if found else "none")

        # --- continuous mode never stops
        client.delete("/api/sim/fault")
        client.post("/api/sim/mode", json={"mode": "continuous"})
        collect(ws, 10)
        steady = {m["state"] for m in collect(ws, 2 * CYCLE_S)}
        check("continuous mode: never STOPPED over 2 cycle lengths", "STOPPED" not in steady, str(sorted(steady)))

        # --- phase imbalance alert opens within 10 s and clears after the fault
        client.post("/api/sim/fault", json={"type": "phase_imbalance", "severity": 0.8, "ramp_s": 0})
        collect(ws, 10)
        alerts = client.get("/api/alerts").json()["alerts"]
        opened = [a for a in alerts if a["type"] == "imbalance" and a["ended"] is None]
        check("alert: phase_imbalance 0.8 raises an imbalance alert within 10 s", len(opened) == 1,
              opened[0]["explanation"] if opened else "no alert")
        client.delete("/api/sim/fault")
        collect(ws, 10)
        alerts = client.get("/api/alerts").json()["alerts"]
        closed = [a for a in alerts if a["type"] == "imbalance" and a["ended"] is not None]
        check("alert: clears after the fault is removed", bool(closed) and "Lasted" in closed[0]["explanation"],
              f"{len(closed)} closed")

        # --- series ranges count back from the latest ts
        data = client.get("/api/series", params={"scope": "live", "range_s": 60, "signals": "i_mean"}).json()
        check("series: range is relative to the latest ts",
              data["x"][-1] == 0 and -60 <= data["x"][0] < -50, f"x from {data['x'][0]} to {data['x'][-1]}")

        # --- a faulty session for the report
        client.post("/api/sim/fault", json={"type": "bearing_friction", "severity": 1, "ramp_s": 0})
        collect(ws, 5)
        bad = client.post("/api/sessions/start", json={"name": "bad", "condition": "faulty"}).json()
        collect(ws, 60)
        client.post("/api/sessions/stop")
        client.delete("/api/sim/fault")

    # --- energy, factory case, compare
    energy = client.get("/api/energy", params={"scope": base["id"]}).json()["energy"]
    check("energy: EGP = kWh × 2.55 and kgCO₂ = kWh × 0.411",
          math.isclose(energy["egp"], energy["kwh"] * c.TARIFF_EGP_PER_KWH, rel_tol=1e-9)
          and math.isclose(energy["kgco2"], energy["kwh"] * c.EF_KGCO2_PER_KWH, rel_tol=1e-9),
          f"{energy['kwh']:.3f} kWh → EGP {energy['egp']:.2f}, {energy['kgco2']:.3f} kg")
    factory = client.get("/api/factory-case").json()
    base_case = next(s for s in factory["scenarios"] if s["name"] == "base")
    check("factory case: base = 23,100 kWh → EGP 58,905 → USD 1,111 → 9.49 tCO₂",
          round(base_case["kwh_yr"]) == 23_100 and round(base_case["egp_yr"]) == 58_905
          and round(base_case["usd_yr"]) == 1_111 and round(base_case["tco2_yr"], 2) == 9.49,
          f"{base_case['kwh_yr']:.0f} kWh, EGP {base_case['egp_yr']:.0f}")
    rows = {r["feature"]: r for r in client.get("/api/compare", params={"a": base["id"], "b": bad["id"]}).json()["rows"]}
    check("compare: faulty vs healthy shows vibration up by more than 100 %",
          rows["vib_rms"]["pct"] is not None and rows["vib_rms"]["pct"] > 100,
          f"vib_rms {rows['vib_rms']['pct']:+.0f} %")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(_env_file=None, source="simulator", db_path=Path(folder) / "smoke.db", sim_speed=1)
        with TestClient(create_app(settings)) as client:
            run(client)
    print("ALL PASS" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
