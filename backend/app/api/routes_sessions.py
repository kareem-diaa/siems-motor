"""Recording sessions and CSV export."""

import asyncio

from fastapi import APIRouter, HTTPException, Response

from backend.app.api.deps import RuntimeDep
from backend.app.runtime import SessionConflict
from backend.app.schema import Session, SessionStart
from backend.app.storage.export import session_csv

router = APIRouter(prefix="/api/sessions")


@router.post("/start", status_code=201)
async def start(form: SessionStart, runtime: RuntimeDep) -> Session:
    """Start recording a session."""
    try:
        return await runtime.start_session(form)
    except SessionConflict as error:
        raise HTTPException(409, str(error)) from error


@router.post("/stop")
async def stop(runtime: RuntimeDep) -> Session:
    """Stop the running session."""
    try:
        return await runtime.stop_session()
    except SessionConflict as error:
        raise HTTPException(409, str(error)) from error


@router.get("")
async def list_sessions(runtime: RuntimeDep) -> list[Session]:
    """All sessions, newest first."""
    await runtime.flush()
    return await asyncio.to_thread(runtime.db.list_sessions)


@router.get("/{session_id}/export.csv")
async def export(session_id: str, runtime: RuntimeDep) -> Response:
    """Download a session as CSV."""
    if await asyncio.to_thread(runtime.db.get_session, session_id) is None:
        raise HTTPException(404, "no such session")
    await runtime.flush()
    text = await asyncio.to_thread(session_csv, runtime.db, session_id)
    return Response(
        text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="siems-{session_id}.csv"'},
    )
