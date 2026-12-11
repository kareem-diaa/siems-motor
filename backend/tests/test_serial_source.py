"""USB serial source, tested on pyserial's loop:// port (no hardware)."""

import asyncio
import json

import serial
from fastapi.testclient import TestClient

from backend.app.claims import Claim, SourceKind
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.sources.serial_source import SerialSource

LINE = {"device_id": "lab-motor-1", "ts": 12.0, "va": 231.2, "ia": 2.4, "p_w": 500.0, "fw": "x-1.0"}


def line(**changes) -> bytes:
    return (json.dumps({**LINE, **changes}) + "\n").encode()


def loop_opener():
    """An opener that always hands out the same loop:// port, plus that port for the test."""
    port = serial.serial_for_url("loop://", timeout=0.05)
    return (lambda url, baud: port), port


async def collect(source: SerialSource, count: int, timeout: float = 5.0) -> list:
    async def take():
        out = []
        async for reading in source:
            out.append(reading)
            if len(out) == count:
                break
        return out

    return await asyncio.wait_for(take(), timeout)


def test_valid_lines_become_readings_and_logs_are_ignored():
    opener, port = loop_opener()

    async def run():
        source = SerialSource("loop://", opener=opener)
        await source.start()
        port.write(b"# boot: siems-esp32\n" + line(seq=1) + b"\n" + line(seq=2, ts=13.0))
        readings = await collect(source, 2)
        await source.stop()
        return source, readings

    source, readings = asyncio.run(run())
    assert [r.seq for r in readings] == [1, 2]
    assert source.rejected == 0  # the `#` line and the blank line are not errors
    assert readings[0].ts_source == "rx"  # ts 12 s is uptime, so receive time is used


def test_malformed_lines_are_counted_and_skipped():
    opener, port = loop_opener()

    async def run():
        source = SerialSource("loop://", opener=opener)
        await source.start()
        port.write(b"not json\n" + b'{"device_id":"a"}\n' + b'{"device_id":"a","ts":99,"ia":-1}\n')
        port.write(b'{"device_id":"a","ts":2e9,"bogus":1}\n')  # unknown key: kept in extras
        readings = await collect(source, 1)
        await source.stop()
        return source, readings

    source, readings = asyncio.run(run())
    assert source.rejected == 3  # bad JSON, missing ts, negative current
    assert readings[0].extras == {"bogus": 1}


def test_claim_is_unknown_then_measured_or_simulated_by_firmware():
    source = SerialSource("loop://")
    assert source.kind is SourceKind.SERIAL and source.claim is None
    source.parse_line(line(fw="siems-esp32-1.0.0"), rx_ts=1.0)
    assert source.claim is Claim.MEASURED
    source.parse_line(line(fw="siems-esp32-1.0.0-mock"), rx_ts=2.0)
    assert source.claim is Claim.SIMULATED


class FlakyPort:
    """A port that dies after its lines are read, like an unplugged cable."""

    def __init__(self, lines):
        self.lines, self.closed = list(lines), False

    def readline(self, size=-1):
        if self.lines:
            return self.lines.pop(0)
        raise serial.SerialException("device disconnected")

    def close(self):
        self.closed = True


def test_reconnects_after_unplug_and_while_the_port_is_missing():
    attempts = []
    first = FlakyPort([line(seq=1)])
    good, port = loop_opener()

    def opener(url, baud):
        attempts.append(url)
        if len(attempts) == 1:
            return first
        if len(attempts) == 2:  # replug not finished yet: the port does not exist
            raise serial.SerialException("could not open port")
        port.write(line(seq=2))
        return good(url, baud)

    async def run():
        source = SerialSource("COM3", opener=opener, reconnect_s=0.01)
        await source.start()
        readings = await collect(source, 2)
        connected = source.connected
        await source.stop()
        return source, readings, connected

    source, readings, connected = asyncio.run(run())
    assert [r.seq for r in readings] == [1, 2]
    assert len(attempts) == 3 and first.closed
    assert connected and not source.connected


def test_missing_port_never_raises_and_reports_the_error():
    def opener(url, baud):
        raise serial.SerialException("could not open port 'COM9'")

    async def run():
        source = SerialSource("COM9", opener=opener, reconnect_s=0.01)
        await source.start()
        await asyncio.sleep(0.05)
        info = (source.connected, source.last_error)
        await source.stop()
        return info

    connected, error = asyncio.run(run())
    assert not connected and "COM9" in error


def test_api_lists_ports_and_switches_source(tmp_path):
    settings = Settings(_env_file=None, source="simulator", db_path=tmp_path / "t.db", sim_speed=60)
    with TestClient(create_app(settings)) as client:
        assert isinstance(client.get("/api/serial/ports").json()["ports"], list)
        assert client.get("/api/health").json()["serial"] is None
        # a port that does not exist: the source waits for it and reports why
        assert client.post("/api/source", json={"source": "serial", "port": "COM98"}).status_code == 200
        health = client.get("/api/health").json()
        assert health["source"] == "serial" and health["claim"] is None
        assert health["serial"]["port"] == "COM98" and health["serial"]["connected"] is False
        assert client.post("/api/source", json={"source": "mqtt"}).status_code == 422
        assert client.post("/api/source", json={"source": "simulator"}).json() == {"source": "simulator"}
        assert client.get("/api/health").json()["claim"] == "Simulated"
