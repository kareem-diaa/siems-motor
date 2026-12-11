"""Health model: train from a healthy session, read the model card, read the live health."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.api.deps import RuntimeDep
from backend.app.runtime import ModelRefused

router = APIRouter(prefix="/api")


class TrainRequest(BaseModel):
    """The healthy session to learn from."""

    session_id: str


def _model_info(runtime: RuntimeDep) -> dict:
    cal = runtime.calibration
    return {
        "trained": runtime.model is not None,
        "profile": runtime.profile_name,
        "card": runtime.model.card if runtime.model else None,
        # Where the motor-state and idle limits come from. "nameplate" is an unverified input.
        "calibration": {**cal.to_dict(), "idle_limit_w": cal.idle_limit_w, "on_a": cal.on_a,
                        "unverified": cal.source == "nameplate"},
    }


@router.post("/model/train", status_code=201)
async def train(body: TrainRequest, runtime: RuntimeDep) -> dict:
    """Train the Isolation Forest on a session marked healthy and start using it."""
    try:
        await runtime.train_model(body.session_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ModelRefused as error:
        raise HTTPException(422, str(error)) from error
    return _model_info(runtime)


@router.get("/model")
async def model(runtime: RuntimeDep) -> dict:
    """The trained model's card and the calibration in use."""
    return _model_info(runtime)


@router.get("/health/live")
async def live_health(runtime: RuntimeDep) -> dict:
    """Latest health score, contributors and hints. `status` says why a score may be missing."""
    if runtime.model is None:
        return {"status": "no_model", "score": None, "message": "Train baseline in Settings."}
    if runtime.health_latest is None:
        return {"status": "warming_up", "score": None, "message": "Collecting the first 30 s window."}
    return runtime.health_latest
