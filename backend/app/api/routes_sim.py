"""Simulator controls: faults and speed."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.app.api.deps import RuntimeDep
from backend.app.sources.faults import Fault
from backend.app.sources.simulator import SimulatorSource


def get_simulator(runtime: RuntimeDep) -> SimulatorSource:
    """The simulator, or 409 when another source is active."""
    if not isinstance(runtime.source, SimulatorSource):
        raise HTTPException(409, "the simulator is not the active source")
    return runtime.source


SimulatorDep = Annotated[SimulatorSource, Depends(get_simulator)]
router = APIRouter(prefix="/api/sim")


class Speed(BaseModel):
    """Simulated seconds per real second."""

    speed: Literal[1, 10, 60]


@router.post("/fault")
async def inject_fault(fault: Fault, simulator: SimulatorDep) -> list[Fault]:
    """Inject a fault and return all active faults."""
    simulator.model.inject(fault)
    return simulator.model.faults


@router.delete("/fault")
async def clear_faults(simulator: SimulatorDep) -> list[Fault]:
    """Clear every fault."""
    simulator.model.clear_faults()
    return simulator.model.faults


class Mode(BaseModel):
    """`duty_cycle`: start, loaded, light, stop, repeat. `continuous`: steady loaded run."""

    mode: Literal["duty_cycle", "continuous"]


@router.post("/mode")
async def set_mode(body: Mode, simulator: SimulatorDep) -> Mode:
    """Switch the simulator between the duty cycle and a continuous loaded run."""
    simulator.model.set_mode(body.mode)
    return body


@router.post("/speed")
async def set_speed(body: Speed, simulator: SimulatorDep) -> Speed:
    """Run simulated time at ×1, ×10 or ×60."""
    simulator.speed = body.speed
    return body
