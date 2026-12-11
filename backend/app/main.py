"""The FastAPI app. Run it with: uvicorn backend.app.main:app --port 8000"""

import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.app.api import (
    routes_data,
    routes_live,
    routes_model,
    routes_sessions,
    routes_settings,
    routes_sim,
    ws,
)
from backend.app.config import REPO_ROOT, Settings
from backend.app.runtime import Runtime

# Windows can map .js to text/plain in its registry, and browsers then refuse to run modules.
mimetypes.add_type("text/javascript", ".js")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Nothing is opened until the server starts."""
    runtime = Runtime(settings or Settings())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    # /docs and /redoc load their assets from a CDN, so they are off (CLAUDE.md §1).
    app = FastAPI(title="SIEMS monitor", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.runtime = runtime
    for module in (
        routes_live,
        routes_sim,
        routes_sessions,
        routes_data,
        routes_model,
        routes_settings,
        ws,
    ):
        app.include_router(module.router)
    app.mount("/", StaticFiles(directory=REPO_ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
