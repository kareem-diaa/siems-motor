"""The running system: one source → label → store → push to browsers."""

import asyncio
import logging
import time
import uuid
from contextlib import suppress

from backend.app.bus import Bus
from backend.app.claims import data_claim
from backend.app.config import Settings
from backend.app.schema import Reading, Session, SessionStart
from backend.app.sources.base import Source
from backend.app.sources.simulator import SimulatorSource
from backend.app.storage.db import Database, StoredReading

log = logging.getLogger(__name__)

FLUSH_EVERY_S = 1.0


class SessionConflict(Exception):
    """A session is already running, or none is."""


def make_source(settings: Settings) -> Source:
    """Build the configured source. Never falls back to the simulator silently."""
    if settings.source == "simulator":
        return SimulatorSource(seed=settings.sim_seed, speed=settings.sim_speed)
    raise RuntimeError(
        f"SIEMS_SOURCE={settings.source} is not built yet (P0 has only the simulator). "
        "Set SIEMS_SOURCE=simulator."
    )


class Runtime:
    """Owns everything that changes while the app runs. Lives in `app.state.runtime`."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.source = make_source(settings)
        self.bus = Bus()
        self.db: Database  # opened in start()
        self.session: Session | None = None
        self.latest: dict | None = None
        self.accepted = 0
        self.storage_errors = 0
        self.source_error: str | None = None
        self._last_reading: Reading | None = None
        self._buffer: list[StoredReading] = []
        self._flush_lock = asyncio.Lock()
        self._session_lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        """Open the database and start streaming."""
        self.db = await asyncio.to_thread(Database, self.settings.db_file)
        await self.source.start()
        self._tasks = [
            asyncio.create_task(self._ingest()),
            asyncio.create_task(self._flush_regularly()),
        ]

    async def stop(self) -> None:
        """Stop streaming, save what is buffered and close the running session."""
        await self.source.stop()
        for task in self._tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if self.session:
            await self.stop_session()
        await self.flush()
        await asyncio.to_thread(self.db.close)

    async def start_session(self, form: SessionStart) -> Session:
        """Start recording. Raises SessionConflict if a session is already running."""
        async with self._session_lock:
            if self.session:
                raise SessionConflict(f"session {self.session.id} is already running")
            last = self._last_reading
            session = Session(
                **form.model_dump(),
                id=f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}",
                device_id=last.device_id if last else None,
                source=self.source.kind,
                claim=data_claim(
                    self.source.kind, fw=last.fw if last else None, real_test=form.real_test
                ),
                started=time.time(),
            )
            await asyncio.to_thread(self.db.add_session, session)
            self.session = session
            return session

    async def stop_session(self) -> Session:
        """Stop recording. Raises SessionConflict if no session is running."""
        async with self._session_lock:
            if not self.session:
                raise SessionConflict("no session is running")
            session_id, self.session = self.session.id, None
            await self.flush()
            await asyncio.to_thread(self.db.end_session, session_id, time.time())
            return await asyncio.to_thread(self.db.get_session, session_id)

    async def flush(self) -> None:
        """Write buffered readings to disk. On failure they stay buffered for the next try."""
        async with self._flush_lock:
            rows, self._buffer = self._buffer, []
            if not rows:
                return
            try:
                await asyncio.to_thread(self.db.add_readings, rows)
            except Exception:
                self.storage_errors += 1
                self._buffer = rows + self._buffer
                log.exception("could not store %d readings, will retry", len(rows))

    async def _ingest(self) -> None:
        try:
            async for reading in self.source:
                self._accept(reading)
        except Exception as error:
            self.source_error = f"{type(error).__name__}: {error}"
            log.exception("the data source stopped")

    def _accept(self, reading: Reading) -> None:
        """Label one reading, queue it for storage and push it to the browsers."""
        session = self.session
        stored = StoredReading(
            reading=reading,
            source=self.source.kind,
            claim=data_claim(
                self.source.kind,
                fw=reading.fw,
                real_test=session.real_test if session else False,
            ),
            session_id=session.id if session else None,
        )
        self._last_reading = reading
        self._buffer.append(stored)
        self.accepted += 1
        self.latest = {
            "type": "reading",
            "reading": reading.to_message(),
            "rx_ts": reading.rx_ts,
            "ts_source": reading.ts_source,
            "source": stored.source,
            "claim": stored.claim,
            "session_id": stored.session_id,
        }
        self.bus.publish(self.latest)

    async def _flush_regularly(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_EVERY_S)
            await self.flush()
