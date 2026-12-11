# SIEMS monitor

Dashboard and data logger for the SIEMS clamp-on motor kit. It runs on one laptop, with no internet and no cloud.
Rules and architecture: [CLAUDE.md](CLAUDE.md). Build phases: [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md). Message format: [docs/SCHEMA.md](docs/SCHEMA.md).

**Status: P2.** The simulator streams, stores and exports data, and the dashboard has seven pages (Overview, Trends, Baseline vs Live, Alerts, Energy, Fault Test Report, Settings). No hardware is needed.

Quick demo: open Settings, pick speed ×10, then go to *Baseline vs Live*, press *Record baseline now* for a minute, stop it, and inject a bearing fault in Settings.

## Set up (once, needs internet)

Python 3.11 or newer. In PowerShell, from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` in that window first.

## Run (works offline)

```powershell
uvicorn backend.app.main:app --port 8000
```

Open <http://localhost:8000>. The red **SIMULATED DATA** banner must be visible: simulator numbers are never real measurements.

## Try a fault

In a second PowerShell window, while the server runs:

```powershell
# speed up simulated time: 1, 10 or 60
Invoke-RestMethod http://localhost:8000/api/sim/speed -Method Post -ContentType application/json -Body '{"speed":10}'

# inject a fault: severity 0-1, ramp in simulated seconds
Invoke-RestMethod http://localhost:8000/api/sim/fault -Method Post -ContentType application/json -Body '{"type":"bearing_friction","severity":0.7,"ramp_s":20}'

# clear all faults
Invoke-RestMethod http://localhost:8000/api/sim/fault -Method Delete
```

Fault types: `bearing_friction`, `blocked_ventilation`, `phase_imbalance`, `idle_running`, `sensor_dropout`.

## Record a session and export CSV

```powershell
$s = Invoke-RestMethod http://localhost:8000/api/sessions/start -Method Post -ContentType application/json -Body '{"name":"healthy run","condition":"healthy"}'
# wait a while, then:
Invoke-RestMethod http://localhost:8000/api/sessions/stop -Method Post
Invoke-WebRequest "http://localhost:8000/api/sessions/$($s.id)/export.csv" -OutFile healthy.csv
```

## Test

```powershell
pytest -q
python -m scripts.smoke_p0
python -m scripts.smoke_p1
python -m scripts.smoke_p2
```

## Health score (P2)

1. In Settings, record a session with condition **healthy** (5 minutes or more of steady running), stop it, choose it under **Health model** and press **Train baseline**. Or, with the simulator: `python -m scripts.train_baseline --source simulator --minutes 15 --speed 60` (the server picks the model up at its next start).
2. The Overview gauge then shows the health score. It is computed only on steady running windows (30 s, every 5 s), never while the motor is stopped or starting.
3. "Running", "loaded" and "idle" are calibrated from the baseline's own median current and power. The nameplate is used only until a baseline exists, and is shown as **Unverified input**.
4. The model and its card (features, baseline session, claim label, calibration) are saved in `data/models/`.

## Settings

Copy `.env.example` to `.env`, or set variables in the shell, e.g. `$env:SIEMS_SIM_SPEED="10"`.

## macOS / Linux

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
SIEMS_SOURCE=simulator uvicorn backend.app.main:app --port 8000
```

## Rebuild the CSS (only after changing Tailwind classes; needs Node and internet)

```powershell
cd frontend
npx --yes tailwindcss@3.4.19 -c tailwind.config.js -i src.css -o css/app.css --minify
```

`css/app.css` and `vendor/echarts.min.js` (Apache ECharts 5.6.0, Apache-2.0) are committed, so running the app never needs Node or a CDN.
