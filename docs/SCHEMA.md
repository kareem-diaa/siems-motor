# Message schema v1

One JSON object per line, UTF-8, ending in `\n`, at most 512 bytes, once per second. USB serial and MQTT carry the same payload.
CLAUDE.md §5 is the source of truth; the code is `backend/app/schema.py`.

```json
{"device_id":"lab-motor-1","ts":1765450000.0,"va":231.2,"vb":229.8,"vc":230.5,"ia":2.41,"ib":2.38,"ic":2.45,"p_w":1351.8,"pf":0.81,"freq":50.01,"energy_kwh":0.1234,"rpm":1452,"vib_rms":0.062,"temp_c":36.4}
```

| Field | Type | Unit | Required | Meaning |
|---|---|---|---|---|
| `device_id` | string | – | **yes** | e.g. `lab-motor-1`, `sim-1` |
| `ts` | number | Unix s | **yes** | device time; below 1e9 it is treated as uptime (see below) |
| `va` `vb` `vc` | number | V | no | phase voltages, L–N RMS |
| `ia` `ib` `ic` | number | A | no | phase currents, 1 s RMS |
| `p_w` | number | W | no | total active power of the measured phases |
| `pf` | number | 0–1 | no | `p_w` ÷ Σ(V·I) |
| `freq` | number | Hz | no | supply frequency |
| `energy_kwh` | number | kWh | no | cumulative since device reset |
| `rpm` | number | rpm | no | shaft speed |
| `vib_rms` | number | g | no | RMS acceleration, gravity removed, 1 s window |
| `temp_c` | number | °C | no | motor frame temperature |
| `temp_amb_c` | number | °C | no | ambient temperature |
| `seq` | integer | – | no | message counter |
| `fw` | string | – | no | firmware version; contains `mock` for mock builds |

## What the backend does with a line

- **Missing value:** omit the field or send `null`. The dashboard shows "—", never 0.
- **`ts` below 1e9:** the device has no clock, so the backend uses its receive time and stores `ts_source = "rx"`.
- **Unknown key:** stored in `extras`, with a warning in the log.
- **Rejected and counted in `/api/health`:** invalid JSON, a missing required field, a number sent as text, NaN or infinity, a negative value (temperatures may be negative), `pf` above 1, or a line over 512 bytes.

## Motor state

`STOPPED / STARTING / LOADED / LIGHT` is derived by the backend from the currents and stored with each reading. Devices never send it. It is not in the CSV export, so a replay recomputes it.

## CSV export

The columns are the fields above in the same order, then `source`, `claim`, `session_id`, `rx_ts`. Missing values are empty cells.

Changing this schema needs a version bump and edits in `firmware/`, `backend/app/schema.py`, this file and the team message, in one commit.
