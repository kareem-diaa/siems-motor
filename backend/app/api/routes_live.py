"""Health and latest reading."""

from fastapi import APIRouter, HTTPException

from backend.app.api.deps import RuntimeDep
from backend.app.schema import SCHEMA_VERSION
from backend.app.sources.simulator import SimulatorSource

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(runtime: RuntimeDep) -> dict:
    """What is running, how many messages were accepted or rejected, and any errors."""
    source = runtime.source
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
        "session": runtime.session,
        "simulator": (
            {"speed": source.speed, "faults": source.model.faults, "profile": source.profile}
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
