# CLAUDE.md — siems-monitor

Read this whole file before writing any code. It is the source of truth for this repo.
If something here conflicts with a request in chat, stop and ask Kareem.

---

## 1. Purpose

SIEMS (Smart Industrial Energy Management System) is a low-cost, clamp-on monitoring kit for AC induction motors.
This repo holds the **software**: ESP32 firmware, a laptop backend and a web dashboard.

The dashboard compares each motor's **normal cycle** (healthy baseline) with its **live curve**. It flags:

- bearing friction (vibration ↑, temperature ↑, current ↑, power per rpm ↑)
- blocked ventilation (temperature rise ↑ at normal load)
- phase imbalance (current/voltage imbalance % ↑)
- idle running (motor on, low load, low PF → wasted energy)

It turns the flags into **kWh, EGP and kgCO₂**.

**Who uses it:** team SIEMS (SUTech) in the SUTECH × Schneider Electric African Clean Tech program.
The dashboard is the evidence for the pitch slide "Show that your design can work" (Tue 15 Dec 2026).

**Hard constraints**

- P0–P2 must run with **zero hardware and zero internet**. The demo venue may have no Wi-Fi.
- No cloud services, no LLM calls, no external APIs at runtime. No CDN links in the frontend.
- Test benches: the SUTech lab 3-phase motor (main) and maybe a short, supervised, **current-only** recording at Iskraemeco. **Never** production motors.

---

## 2. Honesty and labelling rules (non-negotiable)

Every number shown in the UI, written to an export or printed in a report carries **one** claim label:

| Label | Meaning | Example |
|---|---|---|
| **Measured** | Read from a real sensor (serial/mqtt, non-mock firmware), stored with session metadata | lab bearing test, 15 min healthy vs 15 min faulty |
| **Simulated** | Produced by the simulator, a mock-firmware build, or a synthetic CSV | anything while the simulator is the source |
| **Projected** | Calculated from Measured or locked inputs with a stated formula | "if this motor ran 6,000 h/yr like this → X kWh" |
| **Targeted** | A goal, not a result | "10 % savings", "payback < 1 year" |

Rules:

1. Data is **Measured** when its source is `serial` or `mqtt` **and** the firmware is not a mock build (`fw` does not contain `mock`). Always, with nothing else needed. The operator's "real test" checkbox in the session form does not change the label: it only marks a session as eligible for the Fault Test Report and for pitch numbers.
2. Simulator data and synthetic replays are always **Simulated**. A replay of a recorded real lab run keeps the **Measured** label of the original session, but the UI must say clearly that it is a replay, not live (see §7).
3. Anything scaled from the lab motor to the 55 kW compressor is **Projected**. Week 3 financial figures are **Projected**. The 5 / 10 / 20 % savings scenarios are **Targeted**.
4. In the frontend, every KPI card / chart / table is created through one helper that **requires** a `claim` argument and renders a visible badge. Missing label = thrown error. Each element gets `data-claim="Measured|Simulated|Projected|Targeted"`.
5. Never write "proven", "validated" or "accurate to X %" unless a Measured session backs it. Vibration is RMS acceleration in **g**, **not** ISO 10816 velocity (mm/s): never show ISO severity zones.
6. When a value is missing (single-phase demo, sensor dropout), show "—", never 0 and never an invented value.
7. When there is no data at all, claim badges show "—" (never a label). A nameplate typed in by hand is shown as "Unverified input", without a claim badge.

---

## 3. Locked constants (do not change; import from `backend/app/constants.py`)

```python
# Locked for all program weeks (team decision 27 Nov 2026)
TARIFF_EGP_PER_KWH = 2.55          # EGP/kWh (EgyptERA / Arab Finance, 14 May 2026)
EGP_PER_USD = 53.0                 # CBE rate, confirmed 27 Nov 2026
EF_KGCO2_PER_KWH = 0.411           # IFI harmonized grid factor, Egypt (411 g/kWh)

# Week 1 baseline (Projected) — 55 kW compressor, 70 % load factor, 6,000 h/yr
BASELINE_KWH_YR = 231_000
BASELINE_EGP_YR = 589_050           # 231,000 × 2.55
BASELINE_TCO2_YR = 94.9             # 231 MWh × 0.411

# Week 3 financial model (Projected), 6 Dec 2026 — one pilot = 3 motors, N = 5 yr, excl. VAT
CAPEX_USD = 506                     # EGP 26,799
OPEX_USD_YR = 206
SAVINGS_SCENARIOS = {               # Targeted % → Projected values
    "low":  {"pct": 0.05, "usd_yr": 556},
    "base": {"pct": 0.10, "usd_yr": 1_111, "kwh_yr": 23_100, "tco2_yr": 9.49},
    "high": {"pct": 0.20, "usd_yr": 2_223},
}
PAYBACK_YR = {"base": 0.56, "low": 1.45, "base_cost+20%": 0.70, "low_cost+20%": 1.97}
NPV_USD = {"base": 2_925, "low": 819, "base_cost+20%": 2_668, "low_cost+20%": 561}
ROI_PCT = {"base": 795, "base_cost+20%": 612}
PRICING_PROPOSED = {"setup_egp_per_motor": 15_000, "monthly_egp_per_motor": 500}  # proposed, not agreed
```

Derived values must be computed in code from these constants, never typed by hand:
`EGP = kWh × 2.55`, `USD = EGP ÷ 53`, `kgCO₂ = kWh × 0.411`.
Sanity check (unit test): `23,100 kWh → EGP 58,905 → USD 1,111 → 9,494 kgCO₂`.

---

## 4. Architecture

```
 ┌───────────────┐  1 JSON line/s   ┌──────────────────────────────────────┐   WebSocket   ┌─────────────┐
 │ ESP32 firmware│ ── USB serial ──▶│ FastAPI backend (laptop)              │ ────────────▶ │ Browser SPA │
 │ PZEM, CT, IMU,│ ── MQTT (Wi-Fi)─▶│  sources: simulator | replay |        │ ◀── REST ──── │ (served by  │
 │ DS18B20, RPM  │   phone hotspot  │           serial | mqtt               │               │  FastAPI)   │
 └───────────────┘   local Mosquitto│  bus → features → health → alerts     │               └─────────────┘
                                    │  SQLite + CSV export                  │
                                    └──────────────────────────────────────┘
```

- **One active source at a time**, chosen in Settings or with `SIEMS_SOURCE`. Every source yields validated `Reading` objects onto an in-process async bus.
- **Pipeline per reading (1 Hz):** validate → store → update rolling window → (every 5 s) features → health score + contributors → rule checks (idle, imbalance, thresholds) → alerts → push to WebSocket.
- **Windows:** 30 s rolling window, recomputed every 5 s. Configurable.
- **Motor state tag** (derived by the backend, not part of schema v1): every reading is tagged `STOPPED`, `STARTING`, `LOADED` or `LIGHT` from the mean phase current vs the nameplate current (on above 10 %, LOADED from 80 %, STARTING = inrush above 130 % or the first 5 s after a start). P2 computes health only on LOADED windows. `TODO(VERIFY)`: thresholds until the real motor is known.
- **Time ranges** in Trends/Overlay are relative to the latest `ts` in the selected session or live run, never the wall clock.
- **Storage:** SQLite (`data/siems.db`), one file. CSV export per session.
- **Frontend:** single page, hash routes, vanilla JS modules + Tailwind (pre-built CSS) + ECharts. All vendor files are committed under `frontend/vendor/`.

### Data sources

| Source | Module | Notes |
|---|---|---|
| Simulator | `sources/simulator.py` | Physics-lite 3-phase induction motor. Fault injection with severity 0–1 and ramp time. Seeded and deterministic. Speed ×1 / ×10 / ×60. Mode `duty_cycle` (start, loaded, light, stop) or `continuous` (steady loaded run, matches the 15-min lab test). |
| CSV replay | `sources/replay.py` | Replays any exported session CSV at ×1 / ×10 / ×60. Keeps the original session's claim label and metadata. |
| USB serial | `sources/serial_source.py` | pyserial, 115200 baud. Lines starting with `#` are logs and are ignored. Reconnects automatically. Tests use `serial_for_url("loop://")`. |
| MQTT | `sources/mqtt_source.py` | paho-mqtt to the local Mosquitto. Topic `siems/<device_id>/telemetry`; status/LWT on `siems/<device_id>/status`. |

### ML (scikit-learn only)

- **Features per window:** `i_rms_a/b/c` (mean of the 1 s RMS values), `imbalance_pct` (NEMA: max deviation from mean ÷ mean × 100), `pf_mean`, `p_w_mean`, `p_per_rpm`, `vib_rms_mean`, `temp_rise` (`temp_c − temp_amb_c`, or `temp_c −` the session's first-minute temperature when no ambient sensor), `i_std` (stability).
- Features that are missing (single-phase) are dropped **for that motor profile**; the model is trained on the features the profile actually has.
- **Isolation Forest** trained on a healthy baseline session (`n_estimators=200`, fixed `random_state`). Save it with `joblib` plus a JSON card: feature list, baseline session id, training time, claim label of the baseline.
- **Health score 0–100:** map `score_samples` linearly so that the baseline median = 100 and a floor (baseline 0.5th percentile minus 3 × IQR) = 0, then clip. Smooth with EMA (α = 0.3). Bands: ≥ 80 Healthy, 50–79 Watch, < 50 Alert. An alert needs 3 consecutive windows (debounce).
- **Top contributors:** Isolation Forest has no per-feature attribution, so explain with per-feature robust z-scores against the baseline (`(x − median) / (1.4826 × MAD)`). Show the top 3 with direction and plain-English text, e.g. "Vibration RMS +240 % vs normal → consistent with bearing friction".
- **Fault hints** (rule-based, shown next to the score): bearing = vib ↑ & temp ↑ & p_per_rpm ↑; ventilation = temp_rise ↑ with load ≈ normal; imbalance = imbalance_pct > threshold; idle = see below. They are hints, not diagnoses: word them "consistent with…".
- **Idle running (rules, no ML):** motor ON (`I > I_on`) and `p_w < idle_frac × baseline loaded power` (default 0.4) for ≥ `idle_min_s` (default 20 s). Idle kWh → EGP, kgCO₂ with the locked constants.
- **Optional Random Forest classifier** only after labelled Measured lab data exists (P5+). Until then, the classifier panel says "Needs labelled lab data".

---

## 5. Message schema v1 (shared by firmware, backend and the team message)

One JSON object per line, UTF-8, `\n`-terminated, ≤ 512 bytes, sent once per second.
Same payload over USB serial and over MQTT.

```json
{"device_id":"lab-motor-1","ts":1765450000.0,"va":231.2,"vb":229.8,"vc":230.5,"ia":2.41,"ib":2.38,"ic":2.45,"p_w":1351.8,"pf":0.81,"freq":50.01,"energy_kwh":0.1234,"rpm":1452,"vib_rms":0.062,"temp_c":36.4}
```

| Field | Type | Unit | Required | Meaning |
|---|---|---|---|---|
| `device_id` | string | — | **yes** | `lab-motor-1`, `iskra-test-1`, `sim-1` … |
| `ts` | number | Unix s | **yes** | Device time. If the device has no clock (no NTP on an offline hotspot), it sends uptime seconds (< 1e9); the backend then uses receive time and stores `ts_source="rx"`. |
| `va`,`vb`,`vc` | number | V (L–N RMS) | no | phase voltages |
| `ia`,`ib`,`ic` | number | A RMS | no | phase currents (1 s RMS) |
| `p_w` | number | W | no | total active power (sum of measured phases) |
| `pf` | number | 0–1 | no | total PF = ΣP ÷ Σ(V·I) |
| `freq` | number | Hz | no | supply frequency |
| `energy_kwh` | number | kWh | no | cumulative since device reset (sum of phases) |
| `rpm` | number | rpm | no | shaft speed |
| `vib_rms` | number | g | no | RMS acceleration, gravity removed, 1 s window |
| `temp_c` | number | °C | no | motor frame temperature |
| `temp_amb_c` | number | °C | no | *optional extra:* ambient temperature (for temperature rise) |
| `seq` | int | — | no | *optional extra:* message counter (detects drops) |
| `fw` | string | — | no | *optional extra:* firmware version; contains `mock` for mock builds |

Rules:
- Missing fields are **omitted** (or `null`). Single-phase demo sends only `va`, `ia`, `p_w`, `pf`, `freq`, `energy_kwh` + sensors. In a single-phase demo on a 3-phase motor, `p_w` is **one phase only**; any "×3 total" is **Projected**.
- The backend validates with Pydantic, rejects malformed lines (counts them in `/api/health`), stores unknown keys in an `extras` JSON column and logs a warning.
- Current-only recording (Iskraemeco, SCT-013 only): `{"device_id":"iskra-test-1","ts":…,"ia":12.3}`.
- Changing the schema requires a version bump (`schema v2`) and edits in `firmware/`, `backend/app/schema.py`, `docs/SCHEMA.md` and the team message, in the same commit.

---

## 6. Folder structure

```
siems-monitor/
├── CLAUDE.md
├── README.md                    # quick start for teammates
├── requirements.txt             # pinned
├── .env.example                 # SIEMS_SOURCE, SIEMS_SERIAL_PORT, SIEMS_MQTT_HOST …
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, static mount, startup/shutdown
│   │   ├── config.py            # pydantic-settings
│   │   ├── constants.py         # §3, locked
│   │   ├── schema.py            # Reading, Session, Alert models (§5)
│   │   ├── bus.py               # asyncio pub/sub
│   │   ├── claims.py            # Claim enum + label rules (§2)
│   │   ├── sources/  base.py simulator.py replay.py serial_source.py mqtt_source.py
│   │   ├── storage/  db.py export.py
│   │   ├── analytics/ features.py health.py rules.py energy.py baseline.py report.py
│   │   └── api/      routes_live.py routes_sessions.py routes_sim.py routes_model.py routes_settings.py ws.py
│   └── tests/
├── frontend/
│   ├── index.html
│   ├── css/app.css              # Tailwind build output (committed)
│   ├── js/  app.js router.js api.js ws.js ui.js(card/claim helpers) theme.js
│   │        pages/ overview.js trends.js overlay.js alerts.js energy.js report.js settings.js
│   ├── vendor/ echarts.min.js
│   └── tailwind.config.js, src.css   # only needed to rebuild app.css
├── firmware/siems-esp32/
│   ├── platformio.ini
│   ├── include/config.example.h # copy to config.h (gitignored): Wi-Fi, MQTT host, sensor flags, pins
│   └── src/main.cpp
├── scripts/                     # smoke tests, training, stream validation, demo data
├── data/                        # gitignored: siems.db, models/, recordings/
│   └── samples/                 # committed: small sample CSVs (Simulated)
└── docs/ BUILD_PLAN.md SCHEMA.md LAB_PROTOCOL.md DEMO_SCRIPT.md
```

---

## 7. UI requirements (summary — details in docs/BUILD_PLAN.md P1)

Pages: **Live Overview** · **Trends** · **Baseline vs Live Overlay** · **Alerts** · **Energy, Cost & CO₂** · **Fault Test Report** · **Settings**.

- Top bar on every page: data-source badge (`SIMULATOR`, `REPLAY`, `USB SERIAL · LIVE`, `MQTT · LIVE`, `NO DATA`), connection dot, motor profile, theme toggle.
- **Banner:** a red, full-width, non-dismissable "SIMULATED DATA" banner whenever the source is the simulator or a synthetic replay. For a replay of a recorded real run, an amber banner: "REPLAY — recorded lab run from <date> (Measured) — not live".
- Dark and light themes; theme saved in localStorage (wrapped in try/catch).
- Presentation-ready: readable at 1920×1080 from the back of a room; large numbers, units always shown, no lorem ipsum, no overflow.
- `?screenshot=1` mode (P5): hides navigation chrome and cursor, fixed 16:9 canvas.

---

## 8. Run commands

Windows (PowerShell) is the primary dev machine; bash equivalents are in the README.

```powershell
# setup (once; needs internet once for pip)
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# run (simulator by default)
$env:SIEMS_SOURCE="simulator"; uvicorn backend.app.main:app --reload --port 8000
# open http://localhost:8000

# tests
pytest -q
python -m scripts.smoke_p0            # and smoke_p1 … smoke_p5 as phases land

# ML baseline from the simulator (fast-forward)
python -m scripts.train_baseline --source simulator --minutes 15 --speed 60

# serial / MQTT
$env:SIEMS_SOURCE="serial"; $env:SIEMS_SERIAL_PORT="COM5"; uvicorn backend.app.main:app --port 8000
$env:SIEMS_SOURCE="mqtt";   $env:SIEMS_MQTT_HOST="127.0.0.1"; uvicorn backend.app.main:app --port 8000
python -m scripts.validate_stream --port COM5 --seconds 10

# firmware (PlatformIO CLI)
cd firmware/siems-esp32; pio run -t upload; pio device monitor -b 115200
```

Mosquitto (P4): `mosquitto -c mosquitto.conf -v` with `listener 1883 0.0.0.0` and `allow_anonymous true`
(local hotspot only; Mosquitto 2.x listens on localhost only without this). Allow port 1883 in Windows Firewall.

---

## 9. Coding conventions

- Python 3.11+, type hints everywhere, `ruff` + `black` defaults, docstrings on public functions.
- Pydantic v2 models for all I/O. FastAPI routers per area. No global mutable state outside the app state object.
- asyncio throughout the backend; blocking I/O (pyserial) runs in a thread via `asyncio.to_thread`.
- Pin dependencies in `requirements.txt`. Allowed: fastapi, uvicorn[standard], pydantic, pydantic-settings, numpy, pandas, scikit-learn, joblib, pyserial, paho-mqtt, pytest, httpx. Ask before adding anything else.
- Frontend: ES modules, no build step except the optional Tailwind rebuild. No frameworks. ECharts only.
- Firmware: Arduino framework on PlatformIO, `esp32dev`. Non-blocking loop; sampling in its own FreeRTOS task. Use ADC1 pins only (ADC2 does not work while Wi-Fi is on).
- Seed every random generator. Tests must not depend on wall-clock timing; use the simulator's virtual clock.
- Small commits, one per task, message `P<n>: <what>`. Never commit `config.h`, `.env`, `data/siems.db` or models.
- When unsure about hardware facts (lab motor rating, pins actually wired), mark `TODO(VERIFY)` and ask. Never guess silently.

---

## 10. Definition of done per phase

A phase is done only when **all** of these hold, and Kareem has reviewed it:

| Phase | Done when |
|---|---|
| **P0** Skeleton + simulator | `pytest -q` green; `python -m scripts.smoke_p0` passes; page loads at `localhost:8000` with Wi-Fi **off**, live numbers tick, red SIMULATED banner visible; fault injection changes the right signals; CSV export header matches §5. |
| **P1** Dashboard UI | All 7 pages render with simulator data, no console errors; dark/light both readable; every KPI/chart has a `data-claim` badge (`smoke_p1` checks it); 1920×1080 with no overflow; alerts and overlay show injected faults. |
| **P2** ML + energy | Baseline training works from the simulator; healthy health median ≥ 85, bearing severity 0.7 → median ≤ 50 within 2 simulated minutes, top contributor includes vibration; idle detection works; EGP/CO₂ equal kWh × locked constants (unit tests with math.isclose; display rounded); Energy page labels Measured/Simulated vs Projected correctly. |
| **P3** Firmware + serial | Firmware builds; `MOCK_SENSORS` build streams valid schema lines from a bare ESP32; real-sensor build streams lines with the wired sensors; `validate_stream` shows ≥ 9 valid lines in 10 s; backend serial source survives an unplug/replug. |
| **P4** MQTT | Simulator → Mosquitto → MQTT source works on the laptop alone; ESP32 on the phone hotspot appears with `MQTT · LIVE`; LWT marks the device offline within 10 s when unplugged; serial + MQTT can be enabled together on the firmware. |
| **P5** Demo polish | Fault Test Report compares two sessions and exports PDF (print) and PNG; screenshot mode works; a recorded lab CSV replays at ×1/×10 with the correct banner and label; the 90-second demo runs end to end offline from a fresh start in under 2 minutes of setup. |
