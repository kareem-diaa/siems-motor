"""Shared route dependencies."""

from typing import Annotated

from fastapi import Depends
from starlette.requests import HTTPConnection

from backend.app.runtime import Runtime


def get_runtime(connection: HTTPConnection) -> Runtime:
    """The app's Runtime; works for HTTP and WebSocket routes."""
    return connection.app.state.runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]
