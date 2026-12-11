"""Health, latest reading and alerts."""

from fastapi import APIRouter, HTTPException

from backend.app.api.deps import RuntimeDep
from backend.app.schema import SCHEMA_VERSION, Alert
from backend.app.sources.serial_source import SerialSource
from backend.app.sources.simulator import SimulatorSource

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(runtime: RuntimeDep) -> dict:
    """What is running, how many messages were accepted or rejected, and any errors."""
    source, settings = runtime.source, runtime.settings
    failed = runtime.source_error or runtime.storage_errors
    return {
        "status": "error" if failed else "ok",
        "schema_version": SCHEMA_VERSION,
        "source": source.kind,
        "claim": source.claim,
        "accepted": runtime.accepted,
        "rejected": source.rejected,
        "storage_errors": runtime.storage_errors,
        "source_error": runtime.source_error,
        "last_rx_ts": runtime.latest["rx_ts"] if runtime.latest else None,
        "state": runtime.latest["state"] if runtime.latest else None,
        "run_first_ts": runtime.first_ts,
        "active_alerts": sum(1 for a in runtime.alerts.values() if a.ended is None),
        "session": runtime.session,
        "config": {
            "serial_port": settings.serial_port,
            "serial_baud": settings.serial_baud,
            "mqtt_host": settings.mqtt_host,
            "mqtt_port": settings.mqtt_port,
        },
        "serial": (
            {
                "port": source.port,
                "connected": source.connected,
                "last_error": source.last_error,
                "fw": source.fw,
            }
            if isinstance(source, SerialSource)
            else None
        ),
        "simulator": (
            {
                "speed": source.speed,
                "mode": source.model.mode,
                "faults": source.model.faults,
                "profile": source.profile,
            }
            if isinstance(source, SimulatorSource)
            else None
        ),
    }


@router.get("/live/latest")
async def latest(runtime: RuntimeDep) -> dict:
    """The most recent reading, in the same form as the WebSocket sends it."""
    if runtime.latest is None:
        raise HTTPException(404, "no data received yet")
    return runtime.latest


@router.get("/alerts")
async def alerts(runtime: RuntimeDep) -> dict:
    """Alerts of this run, oldest first. `t0` is the ts of the first reading (time zero)."""
    return {"t0": runtime.first_ts, "alerts": list(runtime.alerts.values())}


@router.post("/alerts/{alert_id}/ack")
async def acknowledge(alert_id: str, runtime: RuntimeDep) -> Alert:
    """Mark an alert as seen."""
    try:
        return runtime.ack_alert(alert_id)
    except KeyError:
        raise HTTPException(404, "no such alert") from None
