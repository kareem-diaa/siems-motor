"""The running system: one source → tag → label → alerts → store → push to browsers."""

import asyncio
import json
import logging
import time
import uuid
from contextlib import suppress
from pathlib import Path

from backend.app.analytics import calibration as calib
from backend.app.analytics import health as hl
from backend.app.analytics.rules import RuleEngine
from backend.app.analytics.series import Frame, derive_one
from backend.app.analytics.state import StateTracker
from backend.app.bus import Bus
from backend.app.claims import Claim, SourceKind, data_claim
from backend.app.config import Settings
from backend.app.schema import Alert, Reading, Session, SessionStart
from backend.app.sources.base import Source
from backend.app.sources.serial_source import SerialSource
from backend.app.sources.simulator import LAB_MOTOR, SimulatorSource
from backend.app.storage.db import Database, StoredReading

log = logging.getLogger(__name__)

FLUSH_EVERY_S = 1.0


class ModelRefused(Exception):
    """A model cannot be trained from the chosen session; the message says why."""


class SessionConflict(Exception):
    """A session is already running, or none is, or it cannot be labelled yet."""


def make_source(settings: Settings) -> Source:
    """Build the configured source. Never falls back to the simulator silently."""
    if settings.source == "simulator":
        return SimulatorSource(
            seed=settings.sim_seed, speed=settings.sim_speed, mode=settings.sim_mode
        )
    if settings.source == "serial":
        return SerialSource(settings.serial_port, settings.serial_baud)
    raise RuntimeError(
        f"SIEMS_SOURCE={settings.source} is not built yet (only simulator and serial are). "
        "Set SIEMS_SOURCE=simulator or serial."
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
        self.first_ts: float | None = None  # ts of the first reading of this run
        self.run_started_rx = 0.0  # laptop time when this run began: "live" data starts here
        self.accepted = 0
        self.storage_errors = 0
        self.source_error: str | None = None
        # Until a healthy baseline is trained, the nameplate is the only reference.
        # TODO(VERIFY): the real lab motor's nameplate (kW, V, A, rpm).
        rated = settings.motor_rated_a or LAB_MOTOR.rated_i
        self.profile_name = LAB_MOTOR.name
        self.calibration = calib.from_nameplate(rated, LAB_MOTOR.rated_v_ll, LAB_MOTOR.rated_pf)
        self.model: hl.HealthModel | None = None
        self.health = hl.HealthEngine()
        self.health_latest: dict | None = None
        self.tracker = StateTracker(self.calibration.thresholds)
        self.rules = RuleEngine()
        self.rules.set_calibration(self.calibration.idle_limit_w, self.calibration.idle_min_s)
        self.alerts: dict[str, Alert] = {}  # alerts of this run, oldest first
        self._alert_buffer: dict[str, Alert] = {}
        self._last_reading: Reading | None = None
        self._buffer: list[StoredReading] = []
        self._flush_lock = asyncio.Lock()
        self._session_lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        """Open the database and start streaming."""
        self.db = await asyncio.to_thread(Database, self.settings.db_file)
        self.run_started_rx = time.time()
        await self._load_saved_model()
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
        """Start recording. Raises SessionConflict if one is running or the data is unlabelled."""
        async with self._session_lock:
            if self.session:
                raise SessionConflict(f"session {self.session.id} is already running")
            last = self._last_reading
            if last is None and self.source.kind is not SourceKind.SIMULATOR:
                raise SessionConflict("no data received yet, so the session cannot be labelled")
            session = Session(
                **form.model_dump(),
                id=f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}",
                device_id=last.device_id if last else None,
                source=self.source.kind,
                claim=data_claim(self.source.kind, fw=last.fw if last else None),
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

    async def switch_source(self, kind: str, port: str | None = None) -> Source:
        """Change between the simulator and USB serial while running. Starts a fresh live run.

        Raises SessionConflict while a session is recording (its label would be wrong).
        """
        if kind not in ("simulator", "serial"):
            raise ValueError(f"cannot switch to {kind!r}")
        async with self._session_lock:
            if self.session:
                raise SessionConflict("stop the running session before changing the source")
            await self.source.stop()
            self._tasks[0].cancel()
            with suppress(asyncio.CancelledError):
                await self._tasks[0]
            await self.flush()
            if port:
                self.settings.serial_port = port
            self.settings.source = kind  # type: ignore[assignment]
            self.source = make_source(self.settings)
            # a fresh live run: nothing from the previous source may leak into the new one
            self.source_error, self.latest, self.first_ts = None, None, None
            self._last_reading, self.health_latest = None, None
            self.accepted, self.run_started_rx = 0, time.time()
            self.alerts, self._alert_buffer = {}, {}
            self.rules = RuleEngine()
            self.apply_model(self.model)
            await self.source.start()
            self._tasks[0] = asyncio.create_task(self._ingest())
            return self.source

    def apply_model(self, model: hl.HealthModel | None) -> None:
        """Use a trained model: its calibration replaces the nameplate for the motor state and
        the idle limits, and live scoring starts from a clean window."""
        self.model = model
        self.health_latest = None
        if model is not None:
            self.calibration = model.calibration
        self.tracker = StateTracker(self.calibration.thresholds)
        self.rules.set_calibration(self.calibration.idle_limit_w, self.calibration.idle_min_s)
        self.health.set_model(model)

    async def train_model(self, session_id: str) -> hl.HealthModel:
        """Train from a healthy session, save the model and card, and start using it.

        Raises LookupError (no such session) or ModelRefused (the session cannot be a baseline).
        """
        session = await asyncio.to_thread(self.db.get_session, session_id)
        if session is None:
            raise LookupError(f"no such session: {session_id}")
        if session.condition != "healthy":
            raise ModelRefused(
                f"Only a session marked healthy can be the baseline; "
                f"'{session.name}' is marked {session.condition}."
            )
        if session.claim is None:
            raise ModelRefused("The baseline session has no data, so it has no claim label.")
        await self.flush()
        rows = await asyncio.to_thread(self.db.readings, session_id=session_id)
        try:
            model = await asyncio.to_thread(
                hl.train,
                Frame.from_rows(rows),
                profile=self.profile_name,
                session_id=session_id,
                claim=session.claim.value,
            )
        except hl.TrainingError as error:
            raise ModelRefused(str(error)) from error
        path, _ = await asyncio.to_thread(hl.save, model, self.settings.models_dir)
        await asyncio.to_thread(
            self.db.add_model,
            {
                "id": uuid.uuid4().hex[:8],
                "profile": hl.slugify(self.profile_name),
                "session_id": session_id,
                "path": str(path),
                "claim": session.claim.value,
                "created": model.card["trained_at"],
                "card": json.dumps(model.card),
            },
        )
        self.apply_model(model)
        return model

    async def _load_saved_model(self) -> None:
        """Use the newest saved model of this motor profile, if its file is still there."""
        row = await asyncio.to_thread(self.db.latest_model, hl.slugify(self.profile_name))
        if row is None:
            return
        try:
            self.apply_model(await asyncio.to_thread(hl.load, Path(row["path"])))
        except Exception:
            log.exception("could not load the saved model %s; using the nameplate", row["path"])

    def health_claim(self, live: Claim | None) -> Claim | None:
        """Claim of a health number: Simulated if the live data or the baseline was simulated."""
        if live is None or self.model is None:
            return None
        base = self.model.card["baseline_claim"]
        return Claim.SIMULATED if Claim.SIMULATED in (live, base) else live

    def ack_alert(self, alert_id: str) -> Alert:
        """Mark an alert as seen. Raises KeyError for an unknown id."""
        alert = self.alerts[alert_id]
        alert.acknowledged = True
        self._alert_changed(alert)
        return alert

    async def flush(self) -> None:
        """Write buffered readings and alerts. On failure they stay buffered for the next try."""
        async with self._flush_lock:
            rows, self._buffer = self._buffer, []
            alerts, self._alert_buffer = list(self._alert_buffer.values()), {}
            if not rows and not alerts:
                return
            try:
                await asyncio.to_thread(self.db.write_batch, rows, alerts)
            except Exception:
                self.storage_errors += 1
                self._buffer = rows + self._buffer
                for alert in alerts:
                    self._alert_buffer.setdefault(alert.id, alert)
                log.exception("could not store %d readings, will retry", len(rows))

    async def _ingest(self) -> None:
        try:
            async for reading in self.source:
                self._accept(reading)
        except Exception as error:
            self.source_error = f"{type(error).__name__}: {error}"
            log.exception("the data source stopped")

    def _accept(self, reading: Reading) -> None:
        """Tag, label and check one reading, queue it for storage and push it to the browsers."""
        session = self.session
        claim = data_claim(self.source.kind, fw=reading.fw)
        reading.state = self.tracker.update(reading)
        derived = derive_one(reading)
        stored = StoredReading(
            reading=reading,
            source=self.source.kind,
            claim=claim,
            session_id=session.id if session else None,
        )
        self._last_reading = reading
        self.first_ts = reading.ts if self.first_ts is None else self.first_ts
        self._buffer.append(stored)
        self.accepted += 1
        self.latest = {
            "type": "reading",
            "reading": reading.to_message(),
            "derived": derived,
            "state": reading.state,
            "rx_ts": reading.rx_ts,
            "ts_source": reading.ts_source,
            "source": stored.source,
            "claim": claim,
            "session_id": stored.session_id,
        }
        self.bus.publish(self.latest)
        for alert in self.rules.update(reading, derived, claim, stored.session_id):
            self.alerts[alert.id] = alert
            self._alert_changed(alert)
        result = self.health.update(reading)
        if result is not None:
            result["claim"] = self.health_claim(claim)
            self.health_latest = result
            self.bus.publish(result)
            for alert in self.rules.update_health(result, claim, stored.session_id):
                self.alerts[alert.id] = alert
                self._alert_changed(alert)

    def _alert_changed(self, alert: Alert) -> None:
        self._alert_buffer[alert.id] = alert
        self.bus.publish({"type": "alert", "alert": alert.model_dump(mode="json")})

    async def _flush_regularly(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_EVERY_S)
            await self.flush()
