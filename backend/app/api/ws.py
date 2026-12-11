"""Live readings over WebSocket."""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.api.deps import RuntimeDep
from backend.app.bus import Bus

router = APIRouter()


@router.websocket("/ws/live")
async def live(websocket: WebSocket, runtime: RuntimeDep) -> None:
    """Push every reading until the browser leaves."""
    await websocket.accept()
    sender = asyncio.create_task(_send_all(websocket, runtime.bus))
    try:
        while True:
            await websocket.receive()  # browsers send nothing; this notices the disconnect
            if websocket.client_state.name == "DISCONNECTED":
                break
    finally:
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)


async def _send_all(websocket: WebSocket, bus: Bus) -> None:
    with bus.subscribe() as queue:
        try:
            while True:
                await websocket.send_json(await queue.get())
        except (WebSocketDisconnect, RuntimeError):
            return  # the browser left while we were sending
