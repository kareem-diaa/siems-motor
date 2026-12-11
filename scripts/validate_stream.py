"""Check what an ESP32 sends over USB: python -m scripts.validate_stream --port COM5 --seconds 10

Counts valid / invalid schema-v1 lines and `#` log lines, and lists which fields are present.
Exit code 0 when at least 90 % of the expected one line per second is valid and none is invalid.
Close the dashboard (or switch it to the simulator) first: only one program can hold a COM port.
"""

import argparse
import sys
import time
from collections import Counter

import serial

from backend.app.schema import MEASUREMENT_FIELDS, Reading
from backend.app.sources.serial_source import list_serial_ports


def validate(url: str, baud: int, seconds: float) -> tuple[int, int, int, Counter, set[str]]:
    """Read for `seconds`. Returns valid, invalid, log-line counts, field counts and firmware ids."""
    valid = invalid = logs = 0
    fields: Counter = Counter()
    firmware: set[str] = set()
    with serial.serial_for_url(url, baudrate=baud, timeout=0.5) as port:
        port.reset_input_buffer()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            raw = port.readline(1024)
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            if text.startswith("#"):
                logs += 1
                print(f"  log: {text}")
                continue
            try:
                reading = Reading.from_line(text, time.time())
            except ValueError as error:
                invalid += 1
                print(f"  INVALID: {text[:100]!r} -> {error}")
                continue
            valid += 1
            fields.update(reading.to_message().keys())
            if reading.fw:
                firmware.add(reading.fw)
    return valid, invalid, logs, fields, firmware


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", help="e.g. COM5 (default: list the ports and stop)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--seconds", type=float, default=10.0)
    args = parser.parse_args(argv)
    if not args.port:
        ports = list_serial_ports()
        print("Serial ports:", ", ".join(f"{p['device']} ({p['description']})" for p in ports) or "none")
        return 2
    print(f"Reading {args.port} at {args.baud} baud for {args.seconds:g} s ...")
    try:
        valid, invalid, logs, fields, firmware = validate(args.port, args.baud, args.seconds)
    except serial.SerialException as error:
        print(f"Cannot open {args.port}: {error}")
        return 2
    print(f"valid {valid}, invalid {invalid}, log lines {logs}; firmware {sorted(firmware) or '—'}")
    for name in ("device_id", "ts", *MEASUREMENT_FIELDS, "seq", "fw"):
        print(f"  {name:<11} {fields[name]:>3}/{valid}" if fields[name] else f"  {name:<11}   — (not sent)")
    if any("mock" in fw for fw in firmware):
        print("Mock firmware: the dashboard will label this data Simulated.")
    ok = invalid == 0 and valid >= 0.9 * args.seconds
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
