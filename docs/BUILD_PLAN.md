# SIEMS monitor — phased build plan (for Claude Code)

Each phase lists a one-line goal, its tasks, and an acceptance test Kareem can run in **under 2 minutes**.
Stop after every phase for review. Do not start the next phase without Kareem's "go".

**Timeline:** P0–P2 today (Fri 11 Dec), no hardware. P3–P4 when the team's hardware arrives (Fri/Sat). P5 before the workshop (Sun 13 Dec, slots 11:00 and 14:30). Final pitch Tue 15 Dec.
**Zero-hardware rule:** nothing in P0–P2 may import pyserial or paho at module load in a way that fails without a device or a broker, and nothing may fetch from the internet at runtime.

---

## P0 — Skeleton + simulator with fault injection

**Goal:** a running FastAPI app that streams simulated motor data over WebSocket, stores it and exports CSV, with faults you can inject.

Tasks
1. Repo layout as in CLAUDE.md §6; `requirements.txt` pinned; `.env.example`; `README.md` quick start; `.gitignore`.
2. `constants.py` (CLAUDE.md §3) + unit test of the derived values (23,100 kWh → EGP 58,905 → USD 1,111 → 9,494 kgCO₂).
3. `schema.py`: `Reading` (§5) with validation, `extras` capture, `ts_source` logic; `Session`, `Alert`; `claims.py` with the Claim enum and the Measured rule.
4. `bus.py` async pub/sub; `sources/base.py` interface (`start()`, `stop()`, async iterator of `Reading`, `kind`, `claim`).
5. `sources/simulator.py`: 3-phase induction motor, default profile "SUTech lab motor" with placeholder nameplate (`TODO(VERIFY)`: kW, V, A, rpm). Signals: V ≈ 230 V/phase with noise, I and PF vs load, rpm with slip, vib_rms baseline ≈ 0.05 g, first-order thermal model with ambient. A repeating **duty cycle** (start inrush → loaded run → light-load tail → stop) so the overlay page has cycles. Virtual clock, speed ×1/×10/×60, fixed seed.
6. Faults (severity 0–1, ramp seconds), each changing the signals the physics would change:
   - `bearing_friction`: vib ↑ (up to ×5), I +≤ 6 %, temp rise +≤ 12 °C (slow), rpm −≤ 1 %, so p_per_rpm ↑
   - `blocked_ventilation`: thermal time constant and steady rise ↑ (up to +20 °C), current ≈ unchanged
   - `phase_imbalance`: one phase voltage −≤ 5 % → current imbalance up to ≈ 15 %
   - `idle_running`: load → 10 %: I ↓, PF ↓ to ≈ 0.3, P ↓, rpm → near synchronous
   - `sensor_dropout`: drops chosen fields (tests the "—" display)
7. `storage/db.py` SQLite (readings, sessions, alerts, models) + `export.py` CSV per session (header = schema field order + `source`, `claim`, `session_id`, `rx_ts`).
8. API: `GET /api/health`, `GET /api/live/latest`, `WS /ws/live`, `POST/DELETE /api/sim/fault`, `POST /api/sim/speed`, `POST /api/sessions/start|stop`, `GET /api/sessions`, `GET /api/sessions/{id}/export.csv`.
9. Minimal `index.html` served by FastAPI, showing live values + the red SIMULATED DATA banner. Vendor ECharts into `frontend/vendor/` and build `css/app.css` now (one-time internet), so P1 never needs a CDN.
10. `scripts/smoke_p0.py` (uses `TestClient`, no real server needed).

**Acceptance test (≤ 2 min)**
```powershell
pytest -q                                  # all green
python -m scripts.smoke_p0                 # prints PASS lines:
#  PASS ws: ≥5 messages in 6 s (speed ×10)
#  PASS fault: bearing sev=1 → vib_rms mean ≥ 2× baseline within 60 simulated s
#  PASS fault: idle → pf < 0.45 and p_w < 40 % of loaded
#  PASS csv: ≥5 rows, header matches schema v1
#  PASS constants: 23,100 kWh → EGP 58,905 / USD 1,111 / 9,494 kgCO₂
uvicorn backend.app.main:app --port 8000   # then turn Wi-Fi OFF, open http://localhost:8000
```
Look: numbers tick every second, red SIMULATED DATA banner, page styled (proves no CDN).

---

## P1 — Full dashboard UI (polished, presentation-ready, dark/light)

**Goal:** all seven pages working on simulator data, looking good enough to screenshot for the pitch.

Tasks
1. Shell: top bar (logo text "SIEMS", source badge, connection dot, motor profile, theme toggle), left nav, hash router, toast area, banner logic (red simulated / amber replay).
2. `ui.js`: `kpiCard({title, value, unit, claim, trend})`, `chartPanel({…, claim})`, `claimBadge(claim)`. The helpers throw without `claim` and set `data-claim`.
3. **Live Overview:** KPI grid V (per phase), I (per phase), P, PF, freq, RPM, vibration, temperature (+ rise), Health Score gauge 0–100 (P1 placeholder "Model not trained" until P2), active-alert strip, 60 s sparklines.
4. **Trends:** time-range picker (5 min / 30 min / session), multi-series charts (currents, power & PF, vibration, temperature), zoom, export PNG.
5. **Baseline vs Live Overlay:** baseline cycle as median line + p10–p90 band; current cycle on top; deviation shading; table of time-stamped deviations ("t = 42 s: current +8 % above band for 6 s"). Signal selector. With no baseline yet: an empty state with a "Record baseline" button.
6. **Alerts timeline:** vertical timeline, severity colour, explanation text, acknowledge button, filter by type.
7. **Energy, Cost & CO₂:** session kWh, EGP, USD, kgCO₂, idle kWh/EGP/kgCO₂ (idle wired in P2), plus a separate "Factory case (Projected, Week 3 model)" panel from `constants.py`, with its source line. Measured or Simulated values and Projected values must never share one card.
8. **Fault Test Report:** select session A (healthy) and B (faulty); layout skeleton with comparison table and overlay (export comes in P5).
9. **Settings:** data source selector (simulator/replay/serial/mqtt + port/host fields), motor profile editor (name, rated kW/A/rpm, I_on, idle_frac), thresholds, simulator fault panel (sliders for severity, ramp, and Inject / Clear buttons), session start/stop with metadata form (name, healthy/faulty, load description, operator, "real test" checkbox).
10. Dark/light themes with good contrast; Inter / system font; large numerals; consistent spacing. Check at 1920×1080 and 1366×768.
11. `scripts/smoke_p1.py`: Playwright headless if installed (else it prints a manual checklist): opens every route, fails on console errors, fails if any `.kpi, .chart-panel` lacks `data-claim`, checks the banner is present with the simulator source.

**Acceptance test (≤ 2 min)**
```powershell
uvicorn backend.app.main:app --port 8000
python -m scripts.smoke_p1          # PASS 7/7 routes, 0 console errors, 0 unlabelled elements
```
Manual 60-second check: toggle the theme on 2 pages; on Settings inject `phase_imbalance` 0.8 → the Overview imbalance and the Alerts page react within ~10 s; the Overlay shows the live cycle leaving the band.

---

## P2 — ML health score + explanations + idle / cost / CO₂

**Goal:** a Health Score that drops for real reasons, with plain-English contributors, idle-waste detection and money and CO₂ from the locked constants.

Tasks
1. `analytics/features.py`: window features (CLAUDE.md §4) with unit tests on hand-computed examples (imbalance %, p_per_rpm, temp_rise).
2. `analytics/baseline.py`: build the baseline cycle (median and p10–p90 per signal on the time-since-start axis) from a session marked healthy; save it with the model.
3. `analytics/health.py`: Isolation Forest training, score → 0–100 mapping, EMA, bands, debounce, robust z-score contributors, fault-hint rules with "consistent with…" wording.
4. `analytics/rules.py`: idle running, imbalance threshold, over-temperature, sensor-dropout alerts; each alert has `type`, `severity`, `started`, `ended`, `explanation`, `claim`.
5. `analytics/energy.py`: session kWh (prefer integrating `p_w`; use `energy_kwh` deltas as cross-check), idle kWh, EGP/USD/kgCO₂ from constants, and an annualised projection ("at 6,000 h/yr") explicitly labelled Projected.
6. API: `POST /api/model/train {session_id}`, `GET /api/model`, `GET /api/health/live`, `GET /api/energy/session/{id}`.
7. `scripts/train_baseline.py`: records N simulated minutes at speed S into a healthy session, trains, saves `data/models/<profile>.joblib` + card JSON.
8. Wire the gauge, contributors, fault hints and idle numbers into the P1 pages. If no model exists, the gauge says "Train baseline in Settings".
9. Tests: `tests/test_health.py`, `tests/test_energy.py`, `tests/test_rules.py`.

**Acceptance test (≤ 2 min)**
```powershell
python -m scripts.train_baseline --source simulator --minutes 15 --speed 60   # ~15 s
pytest -q backend/tests/test_health.py backend/tests/test_energy.py backend/tests/test_rules.py
python -m scripts.smoke_p2
#  PASS healthy: health median ≥ 85
#  PASS bearing 0.7: health median ≤ 50 within 120 simulated s; top-3 contains vib_rms_mean
#  PASS idle: idle_kwh > 0; EGP == kWh × 2.55; kgCO2 == kWh × 0.411 (math.isclose, rel 1e-9)
#  PASS single-phase profile trains on available features only
```
Look: the Overview gauge falls when you inject a bearing fault, and the contributors read sensibly.

---

## P3 — ESP32 firmware + USB serial source

**Goal:** the real kit streams schema-v1 lines over USB into the same dashboard.

Tasks
1. `firmware/siems-esp32/platformio.ini` (`esp32dev`, 115200), libs: `mandulaj/PZEM-004T-v30`, `bblanchon/ArduinoJson`, `paulstoffregen/OneWire`, `milesburton/DallasTemperature`, `adafruit/Adafruit MPU6050` (or ADXL345 equivalent), `knolleary/PubSubClient` (used in P4).
2. `config.example.h`: `DEVICE_ID`, sensor flags `USE_PZEM` (0/1/3), `USE_SCT`, `USE_MPU`, `USE_DS18B20` (1–2 sensors), `USE_RPM`, `RPM_PULSES_PER_REV`, `MOCK_SENSORS`, `OUT_SERIAL`, `OUT_MQTT`, Wi-Fi and MQTT settings.
3. Default pin map (confirm against what the team actually wires — `TODO(VERIFY)`):
   - PZEM-004T v3 ×1–3 on `Serial2` (RX 16, TX 17), Modbus addresses 0x01/0x02/0x03 (one-time address-setting sketch in `firmware/tools/`); 5 V supply from the ESP32 5 V pin.
   - SCT-013-030 (1 V output) → bias divider (2 × 10 kΩ + 10 µF) → GPIO 34 (ADC1).
   - MPU6050 I²C SDA 21 / SCL 22; DS18B20 one-wire GPIO 4 with 4.7 kΩ pull-up (frame + ambient sensor on one bus).
   - RPM: TCRT5000 digital output (or A3144, powered at 5 V, open-collector with pull-up to **3.3 V**) → GPIO 27, interrupt, debounce.
4. Sampling task: MPU6050 at ≈ 500–1000 Hz → remove gravity (high-pass or subtract the 1 s mean) → RMS over 1 s in g; SCT ADC at ≈ 2 kHz → remove offset → RMS over 1 s; RPM = pulses/s × 60 ÷ ppr; PZEM polled once per second per address; DS18B20 non-blocking conversion.
5. Aggregation: total `p_w` = Σ phases, `pf` = ΣP ÷ Σ(V·I), `energy_kwh` = Σ phases; omit fields of sensors not fitted; `seq`, `fw`.
6. Output: one JSON line per second on Serial; logs only as lines starting with `#`. `MOCK_SENSORS=1` produces realistic synthetic values on a bare board (`fw` contains `mock`).
7. Backend `serial_source.py`: auto-reconnect, `#` lines ignored, malformed-line counter, port picker in Settings (`serial.tools.list_ports`). Test with `serial_for_url("loop://")`.
8. `scripts/validate_stream.py --port COMx --seconds 10`: counts valid / invalid lines and shows which fields are present.
9. `firmware/README.md` for teammates: wiring table, flashing steps, and the safety rule (mains wiring by the lab engineer only).

**Acceptance test (≤ 2 min)**
```powershell
pytest -q backend/tests/test_serial_source.py           # loop:// test, no hardware needed
cd firmware/siems-esp32; pio run                # builds (mock and real envs)
# with an ESP32 plugged in, flashed with the mock env:
python -m scripts.validate_stream --port COM5 --seconds 10   # ≥ 9 valid, 0 invalid
$env:SIEMS_SOURCE="serial"; $env:SIEMS_SERIAL_PORT="COM5"; uvicorn backend.app.main:app --port 8000
```
Look: badge `USB SERIAL · LIVE`, simulated banner **on** for the mock firmware (`fw` has `mock`), off for real sensors. Unplug for 5 s and replug: the stream resumes by itself.

---

## P4 — MQTT source (local Mosquitto, phone hotspot, no internet)

**Goal:** the ESP32 publishes over Wi-Fi to Mosquitto on the laptop; the dashboard reads it.

Tasks
1. `mosquitto.conf` in the repo (`listener 1883 0.0.0.0`, `allow_anonymous true`, persistence off) + Windows firewall note in the README.
2. `mqtt_source.py`: subscribe `siems/+/telemetry`, device filter, reconnect with backoff, device online/offline from `siems/<id>/status` (retained; LWT "offline").
3. Firmware: Wi-Fi + PubSubClient, publish the same JSON line, LWT, reconnect without blocking sampling; serial and MQTT outputs can run together.
4. `scripts/mqtt_pub_sim.py`: publishes simulator readings to the broker (tests the path with no ESP32).
5. Settings page: broker host/port, discovered devices list, and the laptop's current IP addresses shown (so the team can type the right `MQTT_HOST` into `config.h`).

**Acceptance test (≤ 2 min)**
```powershell
mosquitto -c mosquitto.conf -v                  # terminal 1
python -m scripts.mqtt_pub_sim --seconds 30     # terminal 2
$env:SIEMS_SOURCE="mqtt"; uvicorn backend.app.main:app --port 8000   # terminal 3
```
Look: badge `MQTT · LIVE`, values ticking. Then laptop + ESP32 on the phone hotspot: the device appears; unplug the ESP32 → shown offline within 10 s.

---

## P5 — Demo polish

**Goal:** everything needed for the pitch: report export, screenshot mode, replay of recorded lab runs.

Tasks
1. **Fault Test Report:** header (motor, date, operator, load, duration, claim label of each session), comparison table (mean ± std, % change for each feature), health-score distributions, baseline-vs-faulty overlay, alerts raised, auto-written summary sentence using only computed numbers ("Vibration RMS rose from 0.05 g to 0.17 g (+240 %) at the same load"). Export: PDF through a print stylesheet (`window.print()`), PNG for each chart through ECharts `getDataURL`, plus a full-page PNG option (vendored html2canvas is allowed for this).
2. **Screenshot mode** `?screenshot=1`: hides nav and cursor, 1920×1080 canvas, bigger fonts, optional `&theme=light`, `&page=overview`.
3. **CSV replay:** upload or choose a recorded CSV, speed ×1/×10/×60, loop, correct banner/label (red for Simulated, amber "recorded lab run — not live" for Measured recordings); a replayed session can be used as A or B in the report.
4. `scripts/record_session.py`: records from any source into a named session with metadata (used during the lab test).
5. `scripts/make_demo_dataset.py`: generates a Simulated healthy and bearing-fault pair in `data/samples/` so the demo works even if the lab test fails.
6. Optional, only if labelled Measured lab sessions exist: Random Forest classifier (healthy vs bearing) with a confusion matrix on held-out windows, clearly marked as trained on N minutes of one motor.
7. `docs/DEMO_SCRIPT.md` run-through check: cold start → demo in < 2 min of setup, offline.

**Acceptance test (≤ 2 min)**
```powershell
python -m scripts.make_demo_dataset            # 2 sample CSVs (Simulated)
python -m scripts.smoke_p5
#  PASS replay ×10 of healthy.csv → banner=red SIMULATED, claim=Simulated
#  PASS report A=healthy B=bearing → table has vib_rms_mean % change > +100 %
#  PASS PNG export returns a non-empty image
```
Look: open `/#/report` → choose A/B → Ctrl+P → "Save as PDF" gives a clean 1–2 page report; open `/?screenshot=1&page=overview` → clean slide-ready frame.
