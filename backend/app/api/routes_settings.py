"""Source selection: list serial ports and switch between the simulator and USB serial."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.deps import RuntimeDep
from backend.app.runtime import SessionConflict
from backend.app.sources.serial_source import list_serial_ports

router = APIRouter(prefix="/api")


class SourceChoice(BaseModel):
    """Body of POST /api/source."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["simulator", "serial"]
    port: str | None = Field(default=None, min_length=1, max_length=200)


@router.get("/serial/ports")
async def serial_ports() -> dict:
    """Serial ports present on this computer (COM3, COM5 … on Windows)."""
    return {"ports": list_serial_ports()}


@router.post("/source")
async def set_source(choice: SourceChoice, runtime: RuntimeDep) -> dict:
    """Switch the live source. Serial needs a port (or one already configured)."""
    if choice.source == "serial" and not (choice.port or runtime.settings.serial_port):
        raise HTTPException(422, "choose a serial port")
    try:
        source = await runtime.switch_source(choice.source, choice.port)
    except SessionConflict as error:
        raise HTTPException(409, str(error)) from None
    return {"source": source.kind}
