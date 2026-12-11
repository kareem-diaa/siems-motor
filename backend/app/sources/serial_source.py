"""USB serial source: one schema-v1 JSON line per second from the ESP32 (CLAUDE.md §5).

Lines starting with `#` are firmware logs and are ignored. Anything else that is not valid schema v1
is counted in `rejected` (shown in /api/health). If the port disappears (unplugged, reset) the
source keeps retrying until it comes back; it never raises on a missing port.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable

import serial
from serial.tools import list_ports

from backend.app.claims import Claim, SourceKind, data_claim
from backend.app.schema import MAX_LINE_BYTES, Reading
from backend.app.sources.base import Source

log = logging.getLogger(__name__)

READ_TIMEOUT_S = 0.5  # how long one read waits; also how fast stop() takes effect
LINE_LIMIT = MAX_LINE_BYTES * 2  # a longer chunk without a newline is garbage, not a line
DEFAULT_RECONNECT_S = 2.0
_STOP = object()


def list_serial_ports() -> list[dict[str, str]]:
    """Serial ports on this computer, for the Settings picker (e.g. COM3 on Windows)."""
    return [
        {"device": p.device, "description": p.description or "", "hwid": p.hwid or ""}
        for p in sorted(list_ports.comports(), key=lambda p: p.device)
    ]


def _open_port(url: str, baud: int) -> serial.Serial:
    """Open a real port ("COM3", "/dev/ttyUSB0") or a pyserial URL ("loop://")."""
    return serial.serial_for_url(url, baudrate=baud, timeout=READ_TIMEOUT_S)


class SerialSource(Source):
    """Reads readings from a serial port in a worker thread and reconnects when it drops."""

    kind = SourceKind.SERIAL

    def __init__(
        self,
        port: str,
        baud: int = 115200,
        *,
        opener: Callable[[str, int], serial.Serial] = _open_port,
        reconnect_s: float = DEFAULT_RECONNECT_S,
    ) -> None:
        self.port = port
        self.baud = baud
        self.rejected = 0
        self.connected = False
        self.last_error: str | None = None
        self.fw: str | None = None  # firmware string of the last reading
        self._opener = opener
        self._reconnect_s = reconnect_s
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self._running = False
        self._ser: serial.Serial | None = None

    @property
    def claim(self) -> Claim | None:
        """Unknown until the first line shows the firmware; then Measured unless it is a mock."""
        return None if self.fw is None else data_claim(self.kind, fw=self.fw)

    async def start(self) -> None:
        self._running = True
        self._queue = asyncio.Queue()
        self._task = asyncio.create_task(self._pump())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self._close()
        self.connected = False
        self._queue.put_nowait(_STOP)

    async def __aiter__(self) -> AsyncIterator[Reading]:
        while True:
            item = await self._queue.get()
            if item is _STOP:
                return
            yield item

    def _close(self) -> None:
        if self._ser is not None:
            with contextlib.suppress(Exception):
                self._ser.close()
            self._ser = None

    def parse_line(self, raw: bytes, rx_ts: float) -> Reading | None:
        """One received line → a Reading, or None for blank/`#` lines and malformed ones."""
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            return None
        if text.startswith("#"):
            log.debug("device log: %s", text)
            return None
        try:
            reading = Reading.from_line(text, rx_ts)
        except ValueError as error:  # bad JSON, bad types and pydantic errors are all ValueError
            self.rejected += 1
            log.warning("rejected line (%s): %.80s", error.__class__.__name__, text)
            return None
        self.fw = reading.fw
        return reading

    async def _pump(self) -> None:
        """Open, read lines until the port fails, wait, repeat."""
        while self._running:
            try:
                self._ser = await asyncio.to_thread(self._opener, self.port, self.baud)
            except (serial.SerialException, OSError) as error:
                self.connected, self.last_error = False, f"{self.port}: {error}"
                await asyncio.sleep(self._reconnect_s)
                continue
            self.connected, self.last_error = True, None
            log.info("serial port %s open", self.port)
            try:
                while self._running:
                    raw = await asyncio.to_thread(self._ser.readline, LINE_LIMIT)
                    if not raw:  # read timeout, nothing arrived
                        continue
                    reading = self.parse_line(raw, time.time())
                    if reading is not None:
                        self._queue.put_nowait(reading)
            except (serial.SerialException, OSError) as error:
                self.last_error = f"{self.port}: {error}"
                log.warning("serial port lost: %s", error)
            finally:
                self.connected = False
                self._close()
            await asyncio.sleep(self._reconnect_s)
