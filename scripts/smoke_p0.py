"""P0 acceptance test. Runs the real app in memory, so no server is needed.

Usage: python -m scripts.smoke_p0
"""

import csv
import io
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from statistics import mean

from fastapi.testclient import TestClient

from backend.app import constants as c
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.sources.simulator import CYCLE_S

CSV_HEADER = (
    "device_id,ts,va,vb,vc,ia,ib,ic,p_w,pf,freq,energy_kwh,rpm,vib_rms,temp_c,temp_amb_c,"
    "seq,fw,source,claim,session_id,rx_ts"
)
TIME_LIMIT_S = 60
failures = 0


def check(name: str, ok: bool, detail: str) -> None:
    """Print one PASS/FAIL line."""
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name} [{detail}]", flush=True)


def collect(ws, seconds: int) -> list[dict]:
    """The readings of the next `seconds` simulated seconds."""
    out: list[dict] = []
    while len(out) < seconds:
        message = ws.receive_json()
        if message.get("type") == "reading":  # health/alert messages are interleaved
            out.append(message["reading"])
    return out


def loaded(readings: list[dict]) -> list[dict]:
    """Only the fully loaded part of the duty cycle."""
    return [r for r in readings if 10 <= r["seq"] % CYCLE_S < 80]


def avg(readings: list[dict], field: str) -> float:
    return mean(r[field] for r in readings)


def run(client: TestClient) -> None:
    """All checks, in the order of BUILD_PLAN P0."""
    with client.websocket_connect("/ws/live") as ws:
        client.post("/api/sim/speed", json={"speed": 10})
        start, count = time.monotonic(), 0
        while time.monotonic() - start < 6:
            message = ws.receive_json()
            count += message["claim"] == "Simulated"
        check("ws: ≥5 messages in 6 s (speed ×10)", count >= 5, f"{count} messages")

        client.post("/api/sim/speed", json={"speed": 60})
        session = client.post("/api/sessions/start", json={"name": "smoke"}).json()
        healthy = collect(ws, CYCLE_S)
        client.post("/api/sessions/stop")

        fault = {"type": "bearing_friction", "severity": 1, "ramp_s": 10}
        client.post("/api/sim/fault", json=fault)
        faulty = collect(ws, 60)
        # compare each second with the same second of the healthy cycle
        same_second = {r["seq"] % CYCLE_S: r for r in healthy}
        before = [same_second[r["seq"] % CYCLE_S] for r in faulty]
        ratio = avg(faulty, "vib_rms") / avg(before, "vib_rms")
        check(
            "fault: bearing sev=1 → vib_rms mean ≥ 2× baseline within 60 simulated s",
            ratio >= 2,
            f"{avg(before, 'vib_rms'):.3f} g → {avg(faulty, 'vib_rms'):.3f} g, ×{ratio:.1f}",
        )

        client.delete("/api/sim/fault")
        client.post("/api/sim/fault", json={"type": "idle_running", "severity": 1, "ramp_s": 0})
        collect(ws, 5)  # skip readings sent before the fault started
        idle = loaded(collect(ws, CYCLE_S))
        pf, share = avg(idle, "pf"), avg(idle, "p_w") / avg(loaded(healthy), "p_w")
        check(
            "fault: idle → pf < 0.45 and p_w < 40 % of loaded",
            pf < 0.45 and share < 0.40,
            f"pf {pf:.2f}, p_w {share:.0%} of loaded",
        )

    text = client.get(f"/api/sessions/{session['id']}/export.csv").text
    rows = list(csv.DictReader(io.StringIO(text)))
    labelled = all(r["claim"] == "Simulated" for r in rows)
    check(
        "csv: ≥5 rows, header matches schema v1",
        len(rows) >= 5 and text.splitlines()[0] == CSV_HEADER and labelled,
        f"{len(rows)} rows, all Simulated: {labelled}",
    )

    egp = c.kwh_to_egp(23_100)
    usd, co2 = c.egp_to_usd(egp), c.kwh_to_kgco2(23_100)
    check(
        "constants: 23,100 kWh → EGP 58,905 / USD 1,111 / 9,494 kgCO₂",
        (round(egp), round(usd), round(co2)) == (58_905, 1_111, 9_494),
        f"EGP {egp:,.0f} / USD {usd:,.0f} / {co2:,.0f} kgCO₂",
    )


def give_up() -> None:
    """The stream went silent: fail instead of waiting for ever."""
    print(f"FAIL timeout: not finished after {TIME_LIMIT_S} s", flush=True)
    os._exit(1)


def main() -> int:
    """Run with a temporary database. Returns the exit code."""
    sys.stdout.reconfigure(encoding="utf-8")  # older Windows consoles cannot print "≥"
    watchdog = threading.Timer(TIME_LIMIT_S, give_up)
    watchdog.daemon = True
    watchdog.start()
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(_env_file=None, source="simulator", db_path=Path(folder) / "smoke.db")
        with TestClient(create_app(settings)) as client:
            run(client)
    watchdog.cancel()
    print("P0 smoke test:", "FAILED" if failures else "all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
