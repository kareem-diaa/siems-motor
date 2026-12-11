# SIEMS ESP32 firmware

Streams one JSON line per second (schema v1, `docs/SCHEMA.md`) over USB serial, 115200 baud.
Lines starting with `# ` are logs. A sensor that is not fitted or not answering is **omitted**, never sent as 0.

## Safety rule

**Mains wiring (anything on the motor's 230/400 V side) is done only by the lab engineer.**
Everyone else works on the low-voltage side with the motor **off and unplugged**: ESP32, USB, sensors, the clamp's output lead.
Clamp the SCT-013 around **one** conductor, never around the whole cable. Never open the clamp jaws or leave a
current-output CT unloaded on a live conductor (the SCT-013-030 has a built-in burden, so it is safe, but check the model).
Test benches are the SUTech lab motor, or a supervised current-only recording at Iskraemeco. Never a production motor.

## Two builds

| Env | For | `fw` in the data | Dashboard label |
|---|---|---|---|
| `mock` | a bare ESP32, no sensors: tests the USB path | `siems-esp32-1.0.0-mock` | **Simulated** |
| `real` | sensors wired as below | `siems-esp32-1.0.0` | **Measured** |

## Wiring (all pins `TODO(VERIFY)`: change them in `include/config.h` if you wire differently)

| Sensor | ESP32 pin | Notes |
|---|---|---|
| PZEM-004T v3 (1 phase, default) | RX2 = GPIO16 ← PZEM TX, TX2 = GPIO17 → PZEM RX | PZEM TTL side: power its **5 V** pin from the ESP32 **VIN** pin (5 V when powered over USB), GND common. The ESP32 pins are **not 5 V tolerant**: measure the PZEM TX line with a meter, and if it idles near 5 V put a divider (e.g. 1 kΩ + 2 kΩ) or level shifter between PZEM TX and GPIO16. The PZEM RX input accepts the ESP32's 3.3 V. `TODO(VERIFY)` against your module's datasheet/clone. Its mains terminals are for the lab engineer only. 3 phases: `USE_PZEM 3`, addresses 0x01/0x02/0x03 |
| SCT-013-030 (1 V out) | GPIO34 (ADC1) | Bias network: 3.3 V → 10 kΩ → node → 10 kΩ → GND, 10 µF from node to GND, clamp signal into the node through a 10 µF cap, node → GPIO34. Used for `ia` only when `USE_PZEM 0` |
| MPU6050 | SDA GPIO21, SCL GPIO22, 3.3 V, GND | Fix it rigidly on the motor frame (screw or epoxy), not tape |
| 2 × DS18B20 | data GPIO4 | 4.7 kΩ pull-up between data and 3.3 V. Boot prints each sensor's address as a `# DS18B20 #n address ...` line. Warm one in your hand, see which temperature rises, and put the addresses in `DS_FRAME_ADDR` / `DS_AMBIENT_ADDR` in `config.h`. Without them, first found = frame, second = ambient |
| TCRT5000 (RPM) | digital out → GPIO27 | One reflective tape on the shaft. `RPM_PULSES_PER_REV` = tapes per revolution. A3144 hall sensor also works: 5 V supply, pull-up to **3.3 V** |

Use ADC1 pins only (32–39): ADC2 stops working when Wi-Fi is on (P4).

## Flash it (PlatformIO)

1. Install PlatformIO CLI once (needs internet once): `pip install platformio`.
2. `cd firmware/siems-esp32`, then copy `include/config.example.h` to `include/config.h` and edit the sensor flags, pins and `DEVICE_ID`.
   (Without `config.h` the build falls back to the example file.)
3. Plug in the ESP32. Find its port: `python -m scripts.validate_stream` (lists ports) or Device Manager → Ports.
4. Bare board first: `pio run -e mock -t upload`. Then, with sensors wired: `pio run -e real -t upload`.
   If the upload hangs on "Connecting...", hold the board's **BOOT** button until it starts.
5. Watch it: `pio device monitor -b 115200` (close the monitor before using the dashboard; only one program can hold the port).
6. Check the stream, from the repo root: `python -m scripts.validate_stream --port COM5 --seconds 10`. You want ≥ 9 valid and 0 invalid lines.
7. Dashboard: Settings → Data source → pick the port → **Use USB serial**. Or start it with
   `$env:SIEMS_SOURCE="serial"; $env:SIEMS_SERIAL_PORT="COM5"; uvicorn backend.app.main:app --port 8000`.

## Calibration to do with the real motor (until then the numbers are unverified)

- `SCT_AMPS_PER_VOLT` and `ADC_VREF`: compare `ia` with a reference clamp meter at two currents.
- `vib_rms` is RMS acceleration in g (gravity removed). It is not ISO 10816 velocity.
- `ts` is device uptime (no clock offline), so the backend stamps lines with its own receive time.
