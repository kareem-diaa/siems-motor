"""Record a healthy baseline from the simulator, train the health model and save it.

Usage: python -m scripts.train_baseline --source simulator --minutes 15 --speed 60

The simulator's virtual clock is stepped without waiting, so the data is identical at every
--speed and the run takes about a second (--speed is accepted so the BUILD_PLAN command works).
The session is stored in the app database (marked healthy, Simulated) and the model is saved to
data/models/<profile>.joblib with its JSON card. A running server picks the model up after a
restart, or when you train from that session in Settings (POST /api/model/train).
"""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

from backend.app.analytics import health as hl
from backend.app.analytics.calibration import from_nameplate
from backend.app.analytics.series import Frame
from backend.app.analytics.state import StateTracker
from backend.app.claims import Claim, SourceKind
from backend.app.config import Settings
from backend.app.schema import Reading, Session
from backend.app.sources.simulator import LAB_MOTOR, MotorModel
from backend.app.storage.db import Database, StoredReading


def record(db: Database, minutes: float, mode: str, seed: int) -> str:
    """Store a healthy simulated session and return its id."""
    model = MotorModel(seed=seed, duty_cycle=mode == "duty_cycle")
    tracker = StateTracker(from_nameplate(LAB_MOTOR.rated_i, LAB_MOTOR.rated_v_ll, LAB_MOTOR.rated_pf).thresholds)
    session_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    db.add_session(
        Session(
            id=session_id,
            name=f"Simulated healthy baseline ({minutes:g} min, {mode})",
            condition="healthy",
            load_desc=f"simulator, {mode}",
            operator="scripts.train_baseline",
            device_id="sim-1",
            source=SourceKind.SIMULATOR,
            claim=Claim.SIMULATED,
            started=time.time(),
        )
    )
    rows = []
    for _ in range(int(minutes * 60)):
        reading = Reading.from_payload(model.step(), rx_ts=0.0)
        # rx_ts is the (old) simulated time, so a running server's live view never shows it
        reading.rx_ts = reading.ts
        reading.state = tracker.update(reading)
        rows.append(StoredReading(reading=reading, source=SourceKind.SIMULATOR,
                                  claim=Claim.SIMULATED, session_id=session_id))
    db.add_readings(rows)
    db.end_session(session_id, time.time())
    return session_id


def main() -> int:
    """Record, train, save, print. Returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=["simulator"], default="simulator")
    parser.add_argument("--minutes", type=float, default=15.0)
    parser.add_argument("--speed", type=int, choices=[1, 10, 60], default=60)
    parser.add_argument("--mode", choices=["continuous", "duty_cycle"], default="continuous")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--db", type=Path, default=None, help="database file (default: data/siems.db)")
    args = parser.parse_args()

    settings = Settings(db_path=args.db) if args.db else Settings()
    db = Database(settings.db_file)
    try:
        session_id = record(db, args.minutes, args.mode, args.seed)
        frame = Frame.from_rows(db.readings(session_id=session_id))
        model = hl.train(frame, profile=LAB_MOTOR.name, session_id=session_id, claim=Claim.SIMULATED.value)
        path, card = hl.save(model, settings.models_dir)
        db.add_model({"id": uuid.uuid4().hex[:8], "profile": hl.slugify(LAB_MOTOR.name),
                      "session_id": session_id, "path": str(path), "claim": Claim.SIMULATED.value,
                      "created": model.card["trained_at"], "card": json.dumps(model.card)})
    except hl.TrainingError as error:
        print(f"Could not train: {error}")
        return 1
    finally:
        db.close()
    cal = model.calibration
    print(f"Baseline session {session_id}: {args.minutes:g} min, {args.mode}, Simulated")
    print(f"Windows: {model.card['n_windows']}, features: {', '.join(model.features)}")
    print(f"Calibration from baseline: running {cal.i_run_a:.2f} A, {cal.p_run_w:.0f} W; "
          f"idle below {cal.idle_limit_w:.0f} W for {cal.idle_min_s:.0f} s")
    print(f"Saved {path} and {card}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
